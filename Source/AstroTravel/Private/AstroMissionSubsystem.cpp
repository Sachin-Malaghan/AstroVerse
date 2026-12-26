// See CLAUDE.md "Missions".
#include "AstroMissionSubsystem.h"
#include "AstroGeodesy.h"
#include "AstroCrewActor.h"
#include "AstroMissionActors.h"
#include "AstroLaunchSmokeActor.h"
#include "AstroInterstellarSubsystem.h"
#include "AstroVehicleData.h"
#include "Engine/DirectionalLight.h"
#include "Components/DirectionalLightComponent.h"
#include "AstroSimulationSubsystem.h"
#include "AstroTravelSubsystem.h"
#include "BodyTerrain.h"
#include "Camera/CameraComponent.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "HAL/IConsoleManager.h"
#include "Math/AstroConstants.h"
#include "TimeController.h"

DEFINE_LOG_CATEGORY_STATIC(LogAstroMission, Log, All);

static TAutoConsoleVariable<FString> CVarMissionVehicle(
    TEXT("astro.Mission.Vehicle"), TEXT("Garuda"),
    TEXT("Launch vehicle for console launches: Garuda, HLVM3, SaturnV, Shuttle, SLS (rows of DT_Vehicles)"));

static TAutoConsoleVariable<int32> CVarMissionPilotAscent(
    TEXT("astro.Mission.PilotAscent"), 0,
    TEXT("Piloted missions: 0 = autopilot flies the ascent, you take over in orbit (default); 1 = you fly the ascent too"));

namespace
{
    // Ascent profile (mission s, altitude km, downrange km): a heavy launcher's gravity turn to
    // a 200 km orbit. SECO at T+540 s with ~7.4 km/s over the ground (+ Earth's rotation).
    struct FAscentKey { double T, H, X; };
    const FAscentKey Profile[] = {
        { 0, 0, 0 }, { 20, 1.2, 0.05 }, { 60, 11, 1.5 }, { 100, 35, 10 }, { 160, 68, 55 },
        { 220, 110, 170 }, { 300, 150, 420 }, { 420, 185, 950 }, { 540, 200, 1800 } };
    constexpr double SECO = 540.0; // the profile's own orbit insertion; vehicles stretch it (ProfileScale)
    constexpr double OrbitGroundSpeed = 7100.0; // m/s after SECO in Earth's rotating frame
    constexpr double CountdownSeconds = 10.0;
    constexpr double CoastSeconds = 5.0;
    constexpr double RendezvousSeconds = 16.0;
    constexpr double DockedSeconds = 6.0;
    constexpr double WalkoutSeconds = 13.0;  // the crew walk to the camera before the count (when they are installed)
    constexpr double SpacewalkSeconds = 9.0; // ... and two of them work outside as the capsule docks
    constexpr double EarthGM = 3.986004418e14;
    constexpr double EarthOmega = 7.2921159e-5;
    constexpr double Stage1Burn = 160.0; // s of full-throttle burn
    constexpr double Stage2Burn = 430.0;

    double CatmullRom(double P0, double P1, double P2, double P3, double U)
    {
        return 0.5 * ((2.0 * P1) + (-P0 + P2) * U + (2.0 * P0 - 5.0 * P1 + 4.0 * P2 - P3) * U * U + (-P0 + 3.0 * P1 - 3.0 * P2 + P3) * U * U * U);
    }

    struct FMissionEvent { double T; const TCHAR* Text; };
    const FMissionEvent DefaultEvents[] = {
        { 0.0, TEXT("Liftoff!") },
        { 72.0, TEXT("Max-Q: maximum aerodynamic pressure") },
        { 158.0, TEXT("Main engine cutoff") },
        { 160.0, TEXT("Stage separation") },
        { 165.0, TEXT("Second stage ignition") },
        { 215.0, TEXT("Fairing separation - capsule exposed") },
        { 540.0, TEXT("Second stage cutoff - in orbit, 200 km, 7.8 km/s") },
    };

    AActor* ViewActorOf(UWorld* World)
    {
        APlayerController* PC = World ? World->GetFirstPlayerController() : nullptr;
        return PC ? (PC->GetPawn() ? static_cast<AActor*>(PC->GetPawn()) : PC->GetViewTarget()) : nullptr;
    }

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdMissionLaunch(
        TEXT("astro.Mission.Launch"), TEXT("astro.Mission.Launch [Destination|none] [Vehicle | lat lon] - rocket launch, docking, and flight in the ring ship (none: choose in orbit)"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            if (UAstroMissionSubsystem* Mission = UAstroMissionSubsystem::Get(World))
            {
                const FName Dest = Args.Num() > 0 && !Args[0].Equals(TEXT("none"), ESearchCase::IgnoreCase) ? FName(*Args[0]) : NAME_None;
                if (Args.Num() >= 3)
                {
                    Mission->Launch(Dest, FCString::Atod(*Args[1]), FCString::Atod(*Args[2]), TEXT("Custom site"));
                }
                else
                {
                    // From the vehicle's own pad (second argument, else astro.Mission.Vehicle).
                    const FName Vehicle = Args.Num() == 2 ? FName(*Args[1]) : FName(*CVarMissionVehicle.GetValueOnGameThread());
                    const FAstroVehicleRow* Row = FAstroVehicleCatalog::Find(Vehicle);
                    Mission->Launch(Dest, Row ? Row->PadLatDeg : 13.7199, Row ? Row->PadLonDeg : 80.2304,
                        Row ? Row->PadName : FString(TEXT("Satish Dhawan Space Centre, Sriharikota")), false, Vehicle);
                }
            }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdMissionPilot(
        TEXT("astro.Mission.Pilot"), TEXT("astro.Mission.Pilot [Destination] - autopilot to orbit, then you fly the docking (no destination: choose in orbit)"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            if (UAstroMissionSubsystem* Mission = UAstroMissionSubsystem::Get(World))
            {
                Mission->Launch(Args.Num() > 0 ? FName(*Args[0]) : NAME_None, 13.7199, 80.2304, TEXT("Satish Dhawan Space Centre, Sriharikota"), true);
            }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdMissionGo(
        TEXT("astro.Mission.Go"), TEXT("astro.Mission.Go <Body> - once docked in Earth orbit, set out for this body"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            if (UAstroMissionSubsystem* Mission = UAstroMissionSubsystem::Get(World); Mission && Args.Num() > 0)
            {
                Mission->ChooseDestination(FName(*Args[0]));
            }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdStarGo(
        TEXT("astro.Star.Go"), TEXT("astro.Star.Go <system> - fly Odyssey to a star (ProximaCen, TRAPPIST1, Sirius, Sol...)"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            if (UAstroMissionSubsystem* Mission = UAstroMissionSubsystem::Get(World); Mission && Args.Num() > 0)
            {
                Mission->VoyageTo(FName(*FString::Join(Args, TEXT(""))));
            }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdMissionInput(
        TEXT("astro.Debug.PilotInput"), TEXT("astro.Debug.PilotInput <fwd> <right> <up> - hold pilot controls (scripted tests)"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            if (UAstroMissionSubsystem* Mission = UAstroMissionSubsystem::Get(World); Mission && Args.Num() >= 3)
            {
                Mission->SetDebugPilotInput(FVector(FCString::Atof(*Args[0]), FCString::Atof(*Args[1]), FCString::Atof(*Args[2])));
            }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdMissionSkip(TEXT("astro.Mission.SkipTo"), TEXT("astro.Mission.SkipTo <s> : jump ahead to T+s during the ascent (for testing)"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            if (UAstroMissionSubsystem* Mission = UAstroMissionSubsystem::Get(World); Mission && Args.Num() > 0) { Mission->SkipTo(FCString::Atod(*Args[0])); }
        }));

    FAutoConsoleCommandWithWorld GAstroCmdMissionAbort(TEXT("astro.Mission.Abort"), TEXT("End the mission and remove its vehicles"),
        FConsoleCommandWithWorldDelegate::CreateLambda([](UWorld* World)
        {
            if (UAstroMissionSubsystem* Mission = UAstroMissionSubsystem::Get(World)) { Mission->Abort(); }
        }));
}

bool UAstroMissionSubsystem::ShouldCreateSubsystem(UObject* Outer) const
{
    const UWorld* World = Cast<UWorld>(Outer);
    return World && (World->WorldType == EWorldType::Game || World->WorldType == EWorldType::PIE);
}

void UAstroMissionSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
    Super::Initialize(Collection);
    Collection.InitializeDependency<UAstroTravelSubsystem>();
}

UAstroMissionSubsystem* UAstroMissionSubsystem::Get(const UObject* WorldContext)
{
    const UWorld* World = WorldContext ? WorldContext->GetWorld() : nullptr;
    return World ? World->GetSubsystem<UAstroMissionSubsystem>() : nullptr;
}

TStatId UAstroMissionSubsystem::GetStatId() const
{
    RETURN_QUICK_DECLARE_CYCLE_STAT(UAstroMissionSubsystem, STATGROUP_Tickables);
}

bool UAstroMissionSubsystem::IsControllingCamera() const
{
    return Status.bActive && Status.Phase != EAstroMissionPhase::Departure && Status.Phase != EAstroMissionPhase::Parked;
}

bool UAstroMissionSubsystem::IsPiloting() const
{
    const bool bAscent = Status.Phase == EAstroMissionPhase::Countdown || Status.Phase == EAstroMissionPhase::Ascent;
    return Status.bActive && bPiloted && (bAscent ? bPilotAscent
        : (Status.Phase == EAstroMissionPhase::Rendezvous || Status.Phase == EAstroMissionPhase::Departure));
}

void UAstroMissionSubsystem::SetPilotInput(const FVector& Move, const FVector2D& Look, bool bBoost)
{
    PilotMove = DebugMove.IsNearlyZero() ? Move : DebugMove;
    PilotLook += Look;
    bPilotBoost = bBoost;
}

void UAstroMissionSubsystem::Fail(const FString& Why)
{
    Status.Phase = EAstroMissionPhase::Failed;
    PhaseSeconds = 0.0;
    SetEvent(FString::Printf(TEXT("MISSION FAILED - %s.  Try again: Mission button."), *Why));
    Status.PilotText.Reset();
}

FAstroVector3d UAstroMissionSubsystem::PointBF(double DownrangeM, double AltitudeM) const
{
    const double Theta = DownrangeM / GroundRadius;
    return (SiteUp * FMath::Cos(Theta) + SiteEast * FMath::Sin(Theta)) * (GroundRadius + DeckHeight + AltitudeM);
}

void UAstroMissionSubsystem::StepPilotAscent(double RealDt)
{
    // Controls (real time): W/S throttle, A/D or mouse drag pitch over toward the horizon.
    PThrottle = FMath::Clamp(PThrottle + PilotMove.X * 0.7 * RealDt, 0.0, 1.0);
    PPitch = FMath::Clamp(PPitch + PilotMove.Y * 5.0 * RealDt + PilotLook.X * 0.04, 0.0, 100.0);
    PilotLook = FVector2D::ZeroVector;
    // Time compression: real time on the pad and through liftoff, then 4x (Shift: 12x).
    const double Warp = !bPLiftoff || RealSinceLiftoff < 15.0 ? 1.0 : (bPilotBoost ? 12.0 : 4.0);
    double Remaining = RealDt * Warp;
    while (Remaining > 1e-6 && Status.Phase == EAstroMissionPhase::Ascent)
    {
        const double Hs = FMath::Min(Remaining, 0.05);
        Remaining -= Hs;
        MissionTime += Hs;
        const double R = GroundRadius + PH;
        const double G = EarthGM / (R * R);
        double A = 0.0;
        if (PStage == 1 && PUsed1 < Stage1Burn)
        {
            const double F = PUsed1 / Stage1Burn;
            A = PThrottle * FMath::Min(13.0 / (1.0 - 0.62 * F), 32.0);
            PUsed1 += PThrottle * Hs;
            if (PUsed1 >= Stage1Burn)
            {
                PStage = 2;
                PIgniteTimer = 3.0;
                SetEvent(TEXT("First stage empty - stage separation"));
            }
        }
        else if (PStage == 2)
        {
            if (!bPIgnited2)
            {
                PIgniteTimer -= Hs;
                if (PIgniteTimer <= 0.0)
                {
                    bPIgnited2 = true;
                    SetEvent(TEXT("Second stage ignition"));
                }
            }
            else if (PUsed2 < Stage2Burn)
            {
                const double F = PUsed2 / Stage2Burn;
                A = PThrottle * FMath::Min(9.5 / (1.0 - 0.72 * F), 28.0);
                PUsed2 += PThrottle * Hs;
            }
        }
        const double P = FMath::DegreesToRadians(PPitch);
        const double VRot = EarthOmega * R * CosLat;
        const double VxAir = PVx - VRot;
        const double V = FMath::Sqrt(PVh * PVh + VxAir * VxAir);
        const double Rho = 1.225 * FMath::Exp(-PH / 8500.0);
        const double Drag = 5e-5 * Rho * V * V;
        const double DragH = V > 1.0 ? Drag * PVh / V : 0.0, DragX = V > 1.0 ? Drag * VxAir / V : 0.0;
        if (!bPLiftoff)
        {
            if (A * FMath::Cos(P) <= G)
            {
                continue; // held down on the pad until thrust beats weight
            }
            bPLiftoff = true;
            RealSinceLiftoff = 0.0;
            SetEvent(TEXT("Liftoff!"));
        }
        PVh += (A * FMath::Cos(P) - G + PVx * PVx / R - DragH) * Hs;
        PVx += (A * FMath::Sin(P) - PVx * PVh / R - DragX) * Hs;
        PH += PVh * Hs;
        PX += (PVx / R - EarthOmega * CosLat) * GroundRadius * Hs;
        if (!bPMaxQ && PH > 11000.0)
        {
            bPMaxQ = true;
            SetEvent(TEXT("Max-Q: maximum aerodynamic pressure"));
        }
        if (PH < 0.0)
        {
            Fail(TEXT("the rocket came back down"));
            return;
        }
        const double VCirc = FMath::Sqrt(EarthGM / R);
        if (PH > 140000.0 && PVx >= VCirc * 0.995)
        {
            OrbitX0 = PX;
            OrbitH = PH;
            OrbitGround = (PVx / R - EarthOmega * CosLat) * GroundRadius;
            OrbitT0 = MissionTime;
            Status.Phase = EAstroMissionPhase::Coast;
            PhaseSeconds = 0.0;
            PThrottle = 0.0;
            SetEvent(FString::Printf(TEXT("ORBIT! %.0f km at %.2f km/s - engines off"), PH / 1000.0, PVx / 1000.0));
            return;
        }
        if (PStage == 2 && PUsed2 >= Stage2Burn && PVh < 0.0 && PH < 120000.0)
        {
            Fail(TEXT("out of fuel before reaching orbital speed"));
            return;
        }
    }
    // Guidance: a gravity turn - tip over early, then hold the climb rate that ends near 200 km.
    double Target;
    if (PH < 70000.0)
    {
        Target = FMath::Min(80.0, 90.0 * FMath::Sqrt(FMath::Max(PH - 800.0, 0.0) / 70000.0));
    }
    else
    {
        const double WantVh = (200000.0 - PH) * 0.012;
        Target = FMath::Clamp(90.0 + (PVh - WantVh) * 0.03, 60.0, 100.0);
    }
    const double R = GroundRadius + PH;
    const double Fuel = PStage == 1 ? Stage1Burn - PUsed1 : Stage2Burn - PUsed2;
    Status.PilotText = FString::Printf(
        TEXT("THROTTLE %3.0f%%     PITCH %2.0f deg from vertical  (target %2.0f)     STAGE %d fuel %3.0f s\n")
        TEXT("Orbital speed %.2f of %.2f km/s needed     climb %+.0f m/s\n")
        TEXT("%s"),
        PThrottle * 100.0, PPitch, Target, PStage, FMath::Max(Fuel, 0.0), PVx / 1000.0, FMath::Sqrt(EarthGM / R) / 1000.0, PVh,
        !bPLiftoff ? TEXT("Hold W to throttle up and lift off.   A / D (or drag the mouse) to pitch over.")
                   : TEXT("W / S throttle     A / D or mouse drag: pitch     Shift: faster time     follow the target pitch"));
}

void UAstroMissionSubsystem::StepPilotDocking(double RealDt)
{
    const double Target = PilotShipAhead - 0.3;
    if (bAutoDock)
    {
        const FVector Want((Target - DockR.X) * 0.12, -DockR.Y * 0.3, -DockR.Z * 0.3);
        DockV = FMath::Lerp(DockV, Want.GetClampedToMaxSize(4.0), 1.0 - FMath::Exp(-1.5 * RealDt));
    }
    else
    {
        // RCS: small, realistic accelerations; no drag in orbit, so you must brake too.
        const double Acc = 0.35 * (bPilotBoost ? 3.0 : 1.0);
        DockV += FVector(PilotMove.X, PilotMove.Y, PilotMove.Z) * Acc * RealDt;
    }
    PilotLook = FVector2D::ZeroVector;
    DockR += DockV * RealDt;
    const double Gap = Target - DockR.X;
    const double Lateral = FVector2D(DockR.Y, DockR.Z).Size();
    if (Gap <= 0.0)
    {
        if (DockV.Size() <= 0.8 && Lateral <= 1.5)
        {
            DockR = FVector(Target, 0, 0);
            DockV = FVector::ZeroVector;
            Status.Phase = EAstroMissionPhase::Docked;
            PhaseSeconds = 0.0;
            SetEvent(bAutoDock ? TEXT("Docked (autopilot) - crew transferring to the ship") : TEXT("Soft capture - DOCKED!  Crew transferring to the ship"));
            Status.PilotText.Reset();
            return;
        }
        DockR.X = Target - 0.5;
        DockV.X = -0.4 * FMath::Abs(DockV.X);
        SetEvent(Lateral > 1.5 ? TEXT("Missed the port - line up (A/D, Space/C) and try again") : TEXT("Too fast! Bumped off the port - approach below 0.8 m/s"));
    }
    Status.PilotText = FString::Printf(
        TEXT("RANGE %.1f m     closing %+.2f m/s     offset %.1f m  (%+.1f side, %+.1f up)\n")
        TEXT("Dock below 0.8 m/s and within 1.5 m of the axis.\n")
        TEXT("W / S forward-back     A / D left-right     Space / C up-down     Shift: stronger     N: auto-dock"),
        FMath::Max(Gap, 0.0), DockV.X, Lateral, DockR.Y, DockR.Z);
}

bool UAstroMissionSubsystem::ChooseDestination(FName Body)
{
    const UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    const bool bParked = Status.Phase == EAstroMissionPhase::Parked;
    if (!Status.bActive || (Status.Phase > EAstroMissionPhase::Docked && !bParked) || !Sim || (Body == TEXT("Earth") && !bParked))
    {
        return false;
    }
    FAstroStarSystemInfo Star;
    const bool bStar = Sim->FindBodyIndex(Body) == INDEX_NONE;
    if (bStar && (!FAstroStarSystems::Resolve(Body, Star) || Star.SystemID == Sim->GetSystem().SystemID))
    {
        return false;
    }
    const FString Where = bStar ? Star.DisplayName : Sim->GetRegistry().Get(Sim->FindBodyIndex(Body)).DisplayName.ToString();
    Destination = Body;
    Status.Destination = Body;
    Status.bAwaitingDestination = false;
    Status.PilotText.Reset();
    Status.bIdle = false;
    Status.Title = FString::Printf(TEXT("%s  -  voyage to %s"), ShipName, *Where);
    if (bParked)
    {
        BeginDeparture();
        return Status.bActive;
    }
    if (Status.Phase == EAstroMissionPhase::Docked)
    {
        PhaseSeconds = FMath::Max(PhaseSeconds, DockedSeconds + EvaSeconds - 2.0); // a short beat, then main engines
    }
    SetEvent(FString::Printf(TEXT("Course set for %s"), *Where));
    return true;
}

void UAstroMissionSubsystem::SpawnShip()
{
    FActorSpawnParameters Params;
    Params.Name = MakeUniqueObjectName(GetWorld()->GetCurrentLevel(), AAstroRingShipActor::StaticClass(), TEXT("AstroMissionShip"));
    Ship = GetWorld()->SpawnActor<AAstroRingShipActor>(Params);
    Ship->SetActorHiddenInGame(true);
}

bool UAstroMissionSubsystem::VoyageTo(FName InDestination)
{
    if (Status.bActive && Status.Phase == EAstroMissionPhase::Parked)
    {
        return ChooseDestination(InDestination);
    }
    if (Status.bActive)
    {
        return false; // a launch or flight is under way
    }
    Abort();
    SpawnShip();
    Status.bActive = true;
    Status.VehicleName = ShipName;
    Status.Phase = EAstroMissionPhase::Parked;
    if (!ChooseDestination(InDestination))
    {
        Abort();
        return false;
    }
    return true;
}

bool UAstroMissionSubsystem::Launch(FName InDestination, double LatDeg, double LonDeg, const FString& SiteName, bool bInPiloted, FName InVehicle)
{
    const FName VehicleRowName = InVehicle.IsNone() ? FName(*CVarMissionVehicle.GetValueOnGameThread()) : InVehicle;
    const FAstroVehicleRow* VehicleRow = FAstroVehicleCatalog::Find(VehicleRowName);
    if (!VehicleRow)
    {
        UE_LOG(LogAstroMission, Warning, TEXT("No launch vehicle %s in DT_Vehicles"), *VehicleRowName.ToString());
        return false;
    }
    UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    if (Sim && Sim->IsReady() && !Sim->IsHomeSystem())
    {
        Abort();
        Sim->LoadStarSystem(FAstroStarSystems::Home()); // the pads are all on Earth
    }
    Earth = Sim && Sim->IsReady() ? Sim->FindBodyIndex(TEXT("Earth")) : INDEX_NONE;
    if (Earth == INDEX_NONE || (!InDestination.IsNone() && Sim->FindBodyIndex(InDestination) == INDEX_NONE))
    {
        return false;
    }
    Abort();
    if (UAstroTravelSubsystem* Travel = UAstroTravelSubsystem::Get(this); Travel && Travel->IsTravelling())
    {
        Travel->FinishNow();
    }
    const FBodyDefinition& Def = Sim->GetRegistry().Get(Earth);
    const bool bGeodetic = Def.Terrain.IsValid() && Def.Terrain->UsesGeodeticLatitude();
    SiteUp = AstroGeodesy::SurfaceDirection(LatDeg, LonDeg, Def.EquatorialRadiusMeters, Def.PolarRadiusMeters, bGeodetic);
    SiteEast = FAstroVector3d(0, 0, 1).Cross(SiteUp).Normalized();
    SiteNorth = SiteUp.Cross(SiteEast);
    GroundRadius = (Def.Terrain.IsValid() ? Def.Terrain->EllipsoidRadius(SiteUp) + FMath::Max(Def.Terrain->HeightAt(SiteUp, 0.5), 0.0) : Def.EquatorialRadiusMeters) + 1.5;

    // Launch in daylight: if the Sun is low at the pad, jump to 10:00 local mean solar time.
    const FAstroVector3d SunBF = Def.GetOrientationAt(Sim->GetSimulation().GetSimSeconds()).Transposed()
        * (Sim->GetSimulation().GetBodyState(Sim->GetRegistry().GetStarIndex()).Position - Sim->GetSimulation().GetBodyState(Earth).Position).Normalized();
    if (SunBF.Dot(SiteUp) < 0.25)
    {
        if (UTimeController* Time = UTimeController::Get(this))
        {
            const FDateTime Now = Time->GetSimulatedDateTime();
            const double UtcHours = FMath::Fmod(10.0 - LonDeg / 15.0 + 48.0, 24.0);
            FDateTime Day(Now.GetYear(), Now.GetMonth(), Now.GetDay());
            Time->JumpToDateTime(Day + FTimespan::FromHours(UtcHours));
            Time->SetTimeScale(1.0);
            Time->Play();
        }
    }

    FActorSpawnParameters Params;
    // Unique names: an aborted mission's actors keep theirs until garbage collection.
    Params.Name = MakeUniqueObjectName(GetWorld()->GetCurrentLevel(), AAstroRocketActor::StaticClass(), TEXT("AstroMissionRocket"));
    Rocket = GetWorld()->SpawnActor<AAstroRocketActor>(Params);
    if (!Rocket.IsValid() || !Rocket->BuildVehicle(VehicleRowName))
    {
        UE_LOG(LogAstroMission, Warning, TEXT("Launch vehicle %s has no parts (run setup_content.py)"), *VehicleRowName.ToString());
        Abort();
        return false;
    }
    VehicleId = VehicleRowName;
    VehicleHeight = VehicleRow->HeightM;
    VehicleSECO = VehicleRow->OrbitSeconds;
    ProfileScale = VehicleSECO / SECO;
    DeckHeight = VehicleRow->PadDeckHeightM;
    DockPointM = VehicleRow->DockPointM;
    DockDirection = VehicleRow->DockDirection.IsNearlyZero() ? FVector::ZAxisVector : VehicleRow->DockDirection;
    CraftCentreM = Rocket->GetCraftCentreM();
    GroupSep.Reset();
    Events.Reset();
    for (const FAstroVehicleEventRow* E : FAstroVehicleCatalog::Events(VehicleRowName))
    {
        Events.Emplace(E->TimeS, E->Text);
    }
    if (Events.Num() == 0)
    {
        for (const FMissionEvent& E : DefaultEvents)
        {
            Events.Emplace(E.T * ProfileScale, E.Text);
        }
    }
    SpawnShip();
    Smoke = GetWorld()->SpawnActor<AAstroLaunchSmokeActor>();
    if (Smoke.IsValid())
    {
        Smoke->SetSite(SiteUp * (GroundRadius + 2.0), SiteUp, SiteEast, SiteNorth);
    }
    // Film the sunlit side: a rocket shot against the Sun is a silhouette.
    {
        const FAstroVector3d Sun = Def.GetOrientationAt(Sim->GetSimulation().GetSimSeconds()).Transposed()
            * (Sim->GetSimulation().GetBodyState(Sim->GetRegistry().GetStarIndex()).Position - Sim->GetSimulation().GetBodyState(Earth).Position).Normalized();
        FAstroVector3d Flat = Sun - SiteUp * Sun.Dot(SiteUp);
        Flat = Flat.Length() > 0.05 ? Flat.Normalized() : SiteNorth;
        const FAstroVector3d Across = SiteUp.Cross(Flat);
        const double UpRange = Across.Dot(SiteEast) > 0.0 ? -1.0 : 1.0;
        const FAstroVector3d Tower = Rocket->HasLaunchTower()
            ? SiteNorth * FMath::Cos(Rocket->GetTowerAzimuth()) + SiteEast * FMath::Sin(Rocket->GetTowerAzimuth()) : FAstroVector3d();
        // 37 deg off the Sun, up-range - or as near to that as leaves the tower out of the way.
        for (const double Deg : { 37.0, -37.0, 65.0, -65.0, 90.0, -90.0 })
        {
            const double A = FMath::DegreesToRadians(Deg);
            CameraSide = (Flat * FMath::Cos(A) + Across * (UpRange * FMath::Sin(A))).Normalized();
            if (CameraSide.Dot(Tower) < 0.5)
            {
                break;
            }
        }
        ChaseSide = Sun.Dot(SiteEast.Cross(SiteUp)) >= 0.0 ? 1.0 : -1.0;
    }

    Destination = InDestination;
    Status = FAstroMissionStatus();
    Status.bActive = true;
    Status.Phase = EAstroMissionPhase::Countdown;
    Status.Title = FString::Printf(TEXT("Mission to %s  -  from %s"), *InDestination.ToString(), *SiteName);
    PhaseSeconds = 0.0;
    ClearCrew();
    const bool bCrew = AAstroCrewActor::AssetsPresent();
    // Only on our own launch complex: around the other pads the elevation data has open water.
    CountdownLength = CountdownSeconds + (bCrew && Rocket->HasOwnGrounds() ? WalkoutSeconds : 0.0);
    EvaSeconds = bCrew ? SpacewalkSeconds : 0.0;
    MissionTime = -CountdownLength;
    RealSinceLiftoff = 0.0;
    NextEvent = 0;
    bStageSeparated = false;
    bPiloted = bInPiloted;
    // By default the autopilot flies the ascent and you take over in orbit (astro.Mission.PilotAscent 1: fly it yourself).
    bPilotAscent = bInPiloted && CVarMissionPilotAscent.GetValueOnGameThread() != 0;
    Status.bPiloted = bInPiloted;
    Status.Vehicle = VehicleRowName;
    Status.VehicleName = VehicleRow->DisplayName;
    CosLat = FMath::Sqrt(FMath::Max(0.0, 1.0 - FMath::Square(SiteUp.Z)));
    PX = PH = PVh = 0.0;
    PVx = EarthOmega * (GroundRadius + DeckHeight) * CosLat; // Earth's spin is free speed
    PThrottle = 0.0;
    PPitch = 0.0;
    PStage = 1;
    PUsed1 = PUsed2 = PIgniteTimer = 0.0;
    bPIgnited2 = bPLiftoff = bPMaxQ = bAutoDock = false;
    DockR = DockV = FVector::ZeroVector;
    OrbitX0 = Profile[UE_ARRAY_COUNT(Profile) - 1].X * 1000.0;
    OrbitH = Profile[UE_ARRAY_COUNT(Profile) - 1].H * 1000.0;
    OrbitGround = OrbitGroundSpeed;
    OrbitT0 = VehicleSECO;
    LaunchSiteName = SiteName;
    Status.Destination = InDestination;
    Status.Title = InDestination.IsNone()
        ? FString::Printf(TEXT("%s  -  %s to Earth orbit from %s"), *VehicleRow->DisplayName, bInPiloted ? TEXT("piloted launch") : TEXT("launch"), *SiteName)
        : FString::Printf(TEXT("%s  -  %s to %s from %s"), *VehicleRow->DisplayName, bInPiloted ? TEXT("piloted mission") : TEXT("mission"), *InDestination.ToString(), *SiteName);
    SetEvent(bInPiloted ? TEXT("Countdown - you have the controls at T-0") : TEXT("Countdown - all systems go"));
    UE_LOG(LogAstroMission, Display, TEXT("Mission to %s from %.4f, %.4f"), InDestination.IsNone() ? TEXT("Earth orbit (destination chosen there)") : *InDestination.ToString(), LatDeg, LonDeg);
    return true;
}

void UAstroMissionSubsystem::Abort()
{
    if (Rocket.IsValid()) { Rocket->Destroy(); }
    if (Ship.IsValid()) { Ship->Destroy(); }
    if (Smoke.IsValid()) { Smoke->Destroy(); }
    Smoke.Reset();
    ClearCrew();
    if (Earthshine.IsValid()) { Earthshine->Destroy(); }
    Earthshine.Reset();
    Rocket.Reset();
    Ship.Reset();
    if (UAstroTravelSubsystem* Travel = UAstroTravelSubsystem::Get(this))
    {
        Travel->OnPathApplied.RemoveAll(this);
        Travel->OnTravelArrived.RemoveDynamic(this, &UAstroMissionSubsystem::HandleArrived);
    }
    if (UAstroInterstellarSubsystem* Flight = UAstroInterstellarSubsystem::Get(this))
    {
        Flight->OnPathApplied.RemoveAll(this);
        Flight->OnArrived.RemoveAll(this);
        Flight->Cancel();
    }
    Status = FAstroMissionStatus();
}

void UAstroMissionSubsystem::SetEvent(const FString& Text)
{
    Status.EventText = Text;
    EventTimer = 6.0;
}

FAstroVector3d UAstroMissionSubsystem::TrajectoryBF(double T, double* OutAltitude, double* OutDownrange) const
{
    double H = 0.0, X = 0.0;
    if (T <= 0.0)
    {
        H = X = 0.0;
    }
    else if (T >= OrbitT0)
    {
        H = OrbitH;
        X = OrbitX0 + OrbitGround * (T - OrbitT0);
    }
    else
    {
        // The profile is one heavy launcher's; each vehicle stretches it to its own insertion time.
        const double TP = T / ProfileScale;
        const int32 N = UE_ARRAY_COUNT(Profile);
        int32 i = 0;
        while (i < N - 2 && Profile[i + 1].T < TP) { ++i; }
        const FAscentKey& A = Profile[FMath::Max(i - 1, 0)];
        const FAscentKey& B = Profile[i];
        const FAscentKey& C = Profile[i + 1];
        const FAscentKey& D = Profile[FMath::Min(i + 2, N - 1)];
        const double U = (TP - B.T) / (C.T - B.T);
        if (i == 0)
        {
            // Off the pad: constant acceleration (the spline would dip below the ground here).
            H = B.H + (C.H - B.H) * U * U;
            X = B.X + (C.X - B.X) * U * U;
        }
        else
        {
            // Kept between its keys, so the climb never reverses.
            H = FMath::Clamp(CatmullRom(A.H, B.H, C.H, D.H, U), FMath::Min(B.H, C.H), FMath::Max(B.H, C.H));
            X = FMath::Clamp(CatmullRom(A.X, B.X, C.X, D.X, U), FMath::Min(B.X, C.X), FMath::Max(B.X, C.X));
        }
        H *= 1000.0;
        X *= 1000.0;
    }
    if (OutAltitude) { *OutAltitude = H; }
    if (OutDownrange) { *OutDownrange = X; }
    // Downrange along the great circle heading east from the pad.
    const double Theta = X / GroundRadius;
    return (SiteUp * FMath::Cos(Theta) + SiteEast * FMath::Sin(Theta)) * (GroundRadius + DeckHeight + H);
}

FAstroVector3d UAstroMissionSubsystem::BodyFixedToSim(const UAstroSimulationSubsystem* Sim, const FAstroVector3d& BF) const
{
    const FBodyDefinition& Def = Sim->GetRegistry().Get(Earth);
    return Sim->GetSimulation().GetBodyState(Earth).Position + Def.GetOrientationAt(Sim->GetSimulation().GetSimSeconds()) * BF;
}

FAstroVector3d UAstroMissionSubsystem::BodyFixedDirToSim(const UAstroSimulationSubsystem* Sim, const FAstroVector3d& Dir) const
{
    return Sim->GetRegistry().Get(Earth).GetOrientationAt(Sim->GetSimulation().GetSimSeconds()) * Dir;
}

FVector UAstroMissionSubsystem::ToEngine(const UAstroSimulationSubsystem* Sim, const FAstroVector3d& BF) const
{
    return Sim->SimToEnginePosition(BodyFixedToSim(Sim, BF));
}

FQuat UAstroMissionSubsystem::EngineRotation(const UAstroSimulationSubsystem* Sim, const FAstroVector3d& AxisBF, const FAstroVector3d& UpHintBF, bool bAxisIsZ) const
{
    const FVector Axis = Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, AxisBF)).GetSafeNormal();
    const FVector Hint = Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, UpHintBF)).GetSafeNormal();
    return bAxisIsZ ? FRotationMatrix::MakeFromZX(Axis, Hint).ToQuat() : FRotationMatrix::MakeFromXZ(Axis, Hint).ToQuat();
}

void UAstroMissionSubsystem::PlaceCamera(UAstroSimulationSubsystem* Sim, const FAstroVector3d& CamBF, const FAstroVector3d& LookBF)
{
    // The render origin sits at the camera (Earth's co-rotating frame); the viewer at (0,0,0).
    Sim->SetRenderOriginBodyFixed(Earth, CamBF);
    if (AActor* View = ViewActorOf(GetWorld()))
    {
        View->SetActorLocation(FVector::ZeroVector);
        const FVector Dir = Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, (LookBF - CamBF).Normalized())).GetSafeNormal();
        View->SetActorRotation(FRotationMatrix::MakeFromXZ(Dir, FVector::UpVector).ToQuat());
    }
}

bool UAstroMissionSubsystem::EnsureFillLight()
{
    if (!Earthshine.IsValid())
    {
        FActorSpawnParameters Params;
        Params.Name = MakeUniqueObjectName(GetWorld()->GetCurrentLevel(), ADirectionalLight::StaticClass(), TEXT("AstroEarthshine"));
        Earthshine = GetWorld()->SpawnActor<ADirectionalLight>(Params);
        if (!Earthshine.IsValid())
        {
            return false;
        }
        Earthshine->SetMobility(EComponentMobility::Movable);
        UDirectionalLightComponent* L = Earthshine->GetComponent();
        L->SetAtmosphereSunLight(false);
        L->SetCastShadows(false);
        L->SetForwardShadingPriority(0); // below the Sun (priority 1)
        L->SetLightColor(FLinearColor(0.72f, 0.82f, 1.0f));
        L->bAffectsWorld = true;
    }
    return true;
}

void UAstroMissionSubsystem::UpdateEarthshine(const UAstroSimulationSubsystem* Sim, const FAstroVector3d& UpBF, double Altitude, bool bOn)
{
    if ((!bOn && !Earthshine.IsValid()) || !EnsureFillLight())
    {
        return;
    }
    UDirectionalLightComponent* L = Earthshine->GetComponent();
    if (!bOn)
    {
        L->SetIntensity(0.0f);
        return;
    }
    // Sun illuminance at Earth, the sunlit fraction of the disc below, albedo 0.3, and the part
    // of the sky the Earth fills from this altitude (the ground itself is lit by the sky light).
    const int32 StarIndex = Sim->GetRegistry().GetStarIndex();
    const FBodyDefinition& Star = Sim->GetRegistry().Get(StarIndex);
    const FAstroVector3d ToSun = Sim->GetSimulation().GetBodyState(StarIndex).Position - Sim->GetSimulation().GetBodyState(Earth).Position;
    const double Lux = Star.LuminosityWatts / (4.0 * AstroConstants::Pi * ToSun.Dot(ToSun)) * 93.0;
    const FBodyDefinition& Def = Sim->GetRegistry().Get(Earth);
    const FAstroVector3d SunBF = Def.GetOrientationAt(Sim->GetSimulation().GetSimSeconds()).Transposed() * ToSun.Normalized();
    const double Lit = FMath::Clamp(0.5 + 0.5 * SunBF.Dot(UpBF), 0.0, 1.0);
    const double View = FMath::SmoothStep(2000.0, 60000.0, Altitude) * 0.85;
    L->SetLightColor(FLinearColor(0.72f, 0.82f, 1.0f));
    L->SetIntensity(static_cast<float>(Lux * 0.3 * Lit * View));
    // The light travels up from the Earth (engine-space direction of the local vertical).
    const FVector Dir = Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, UpBF)).GetSafeNormal();
    Earthshine->SetActorRotation(Dir.Rotation());
}

double UAstroMissionSubsystem::ExposureWhite(const UAstroSimulationSubsystem* Sim) const
{
    // Same meter as the space environment: EV100 = log2(E / 2.5), capped at 23.5.
    const FBodyDefinition& Star = Sim->GetRegistry().Get(Sim->GetRegistry().GetStarIndex());
    const double D = (Sim->GetSimulation().GetBodyState(Sim->GetRegistry().GetStarIndex()).Position - Sim->GetRenderOrigin()).Length();
    const double Lux = Star.LuminosityWatts / (4.0 * AstroConstants::Pi * D * D) * 93.0;
    return 1.2 * FMath::Pow(2.0, FMath::Min(FMath::Log2(FMath::Max(Lux, 5.0) / 2.5), 23.5));
}

void UAstroMissionSubsystem::Tick(float DeltaTime)
{
    if (!Status.bActive || !Ship.IsValid() || (Status.Phase <= EAstroMissionPhase::Docked && !Rocket.IsValid()))
    {
        return;
    }
    UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    if (!Sim || !Sim->IsReady())
    {
        return;
    }
    PhaseSeconds += DeltaTime;
    EventTimer -= DeltaTime;
    const double White = ExposureWhite(Sim);
    while (Status.Phase >= EAstroMissionPhase::Ascent && Status.Phase <= EAstroMissionPhase::Docked
        && NextEvent < Events.Num() && MissionTime >= Events[NextEvent].Key)
    {
        SetEvent(Events[NextEvent].Value);
        ++NextEvent;
    }

    switch (Status.Phase)
    {
    case EAstroMissionPhase::Countdown:
        MissionTime = -CountdownLength + PhaseSeconds;
        Status.PhaseText = FString::Printf(TEXT("T-%d"), FMath::CeilToInt(-MissionTime));
        if (bPiloted && !bPilotAscent)
        {
            Status.PilotText = TEXT("Autopilot flies the launch. You take the controls once you are in orbit.");
        }
        if (bPilotAscent)
        {
            Status.PilotText = TEXT("You are the pilot.  At T-0 hold W to throttle up; once climbing, press D (or drag) to pitch over toward the horizon.");
        }
        if (MissionTime >= 0.0)
        {
            Status.Phase = EAstroMissionPhase::Ascent;
            PhaseSeconds = 0.0;
            MissionTime = 0.0;
        }
        break;
    case EAstroMissionPhase::Ascent:
    {
        RealSinceLiftoff += DeltaTime;
        if (bPilotAscent)
        {
            StepPilotAscent(DeltaTime);
            Status.PhaseText = PStage == 1 ? TEXT("Ascent - first stage (you are flying)") : bPIgnited2 ? TEXT("Ascent - second stage (you are flying)") : TEXT("Staging");
            if (Status.Phase != EAstroMissionPhase::Ascent)
            {
                break;
            }
            break;
        }
        // 1x for the liftoff, then ramp to ~9x so the climb to orbit takes about a minute.
        double Rate = 1.0 + 8.0 * FMath::SmoothStep(10.0, 18.0, RealSinceLiftoff);
        // Slow down to watch every separation happen.
        for (int32 i = 0; Rocket.IsValid() && i < Rocket->NumGroups(); ++i)
        {
            const double Since = MissionTime - Rocket->GroupSeparateAt(i);
            if (Rocket->GroupSeparateAt(i) >= 0.0 && Rocket->GroupSeparateAt(i) < VehicleSECO)
            {
                Rate = FMath::Min(Rate, FMath::Lerp(9.0, 1.6, FMath::SmoothStep(-9.0, -3.0, Since) * (1.0 - FMath::SmoothStep(9.0, 15.0, Since))));
            }
        }
        MissionTime = FMath::Min(MissionTime + DeltaTime * Rate * ProfileScale, VehicleSECO);
        const double FirstSep = Rocket.IsValid() ? Rocket->GetFirstSeparation() : -1.0;
        Status.PhaseText = FirstSep < 0.0 || MissionTime < FirstSep ? TEXT("Ascent - first stage") : TEXT("Ascent - upper stage");
        if (MissionTime >= VehicleSECO)
        {
            Status.Phase = EAstroMissionPhase::Coast;
            PhaseSeconds = 0.0;
        }
        break;
    }
    case EAstroMissionPhase::Coast:
        MissionTime += DeltaTime * 3.0;
        Status.PhaseText = FString::Printf(TEXT("In orbit - %s ahead"), ShipName);
        if (bPiloted && !bPilotAscent)
        {
            Status.PilotText = FString::Printf(TEXT("Autopilot has you in orbit. You take control for the docking with %s in a moment."), ShipName);
        }
        if (PhaseSeconds >= CoastSeconds)
        {
            Status.Phase = EAstroMissionPhase::Rendezvous;
            PhaseSeconds = 0.0;
            SetEvent(bPiloted ? FString::Printf(TEXT("You have control - fly to %s's docking port"), ShipName)
                              : FString::Printf(TEXT("Rendezvous with %s"), ShipName));
        }
        break;
    case EAstroMissionPhase::Rendezvous:
        MissionTime += DeltaTime * 3.0;
        Status.PhaseText = TEXT("Rendezvous and docking");
        if (bPiloted)
        {
            StepPilotDocking(DeltaTime);
        }
        else if (PhaseSeconds >= RendezvousSeconds)
        {
            Status.Phase = EAstroMissionPhase::Docked;
            PhaseSeconds = 0.0;
            SetEvent(TEXT("Docked - crew transferring to the ship"));
        }
        break;
    case EAstroMissionPhase::Docked:
        MissionTime += DeltaTime * 3.0;
        Status.PhaseText = FString::Printf(TEXT("Crew aboard %s"), ShipName);
        Status.bAwaitingDestination = Destination.IsNone() && PhaseSeconds >= 2.0;
        if (Status.bAwaitingDestination)
        {
            Status.PhaseText = FString::Printf(TEXT("Crew aboard %s in Earth orbit - choose a destination"), ShipName);
            Status.PilotText = TEXT("Where to? Pick a destination in the panel (bottom right) and press ENGAGE.");
        }
        if (PhaseSeconds >= DockedSeconds + EvaSeconds && !Destination.IsNone())
        {
            BeginDeparture();
            return;
        }
        break;
    case EAstroMissionPhase::Failed:
        Status.PhaseText = TEXT("Mission failed");
        if (PhaseSeconds > 7.0)
        {
            Abort();
            return;
        }
        break;
    case EAstroMissionPhase::Departure:
        if (const UAstroInterstellarSubsystem* Flight = UAstroInterstellarSubsystem::Get(this); Flight && Flight->IsFlying())
        {
            return; // UpdateShipInterstellar
        }
        UpdateEarthshine(Sim, FAstroVector3d(0, 0, 1), 0.0, false);
        Status.PhaseText = FString::Printf(TEXT("%s en route to %s"), ShipName, *Destination.ToString());
        return; // the travel system flies; the ship rides along (OnPathApplied)
    case EAstroMissionPhase::Parked:
    {
        // Parked where it arrived; follows the destination along its orbit.
        const int32 Body = Sim->FindBodyIndex(Destination);
        if (Body == INDEX_NONE)
        {
            Abort(); // the system changed under us (Home)
            return;
        }
        const FAstroVector3d Pos = Sim->GetSimulation().GetBodyState(Body).Position + ParkedOffset;
        const FVector X = Sim->SimToEngineDirection(ParkedBasis.GetColumn(0)), Z = Sim->SimToEngineDirection(ParkedBasis.GetColumn(2));
        Ship->SetShipTransform(Sim->SimToEnginePosition(Pos), FRotationMatrix::MakeFromXZ(X, Z).ToQuat());
        Ship->SetEngines(0.0f, White);
        Status.PhaseText = FString::Printf(TEXT("%s in orbit at %s"), ShipName, *Sim->GetRegistry().Get(Body).DisplayName.ToString());
        Status.PilotText.Reset();
        if (EventTimer < -8.0)
        {
            Status.bIdle = true; // the caption goes; the ship waits for the next destination
        }
        return;
    }
    default:
        return;
    }

    // --- vehicles and camera (launch through docking), all in Earth's body-fixed frame.
    double Altitude = 0.0, Downrange = 0.0;
    const double T = FMath::Max(MissionTime, 0.0);
    const bool bPilotFlight = bPilotAscent && (Status.Phase == EAstroMissionPhase::Countdown || Status.Phase == EAstroMissionPhase::Ascent || Status.Phase == EAstroMissionPhase::Failed);
    FAstroVector3d Base, Ahead, Axis;
    if (bPilotFlight)
    {
        Base = PointBF(PX, PH);
        Altitude = PH;
        Downrange = PX;
        const FAstroVector3d Up = Base.Normalized();
        const FAstroVector3d Down = (PointBF(PX + 10.0, PH) - Base).Normalized();
        const double P = FMath::DegreesToRadians(PPitch);
        Axis = (Up * FMath::Cos(P) + Down * FMath::Sin(P)).Normalized();
        const double R = GroundRadius + PH;
        Ahead = Base + Up * PVh + Down * ((PVx / R - EarthOmega * CosLat) * GroundRadius);
    }
    else
    {
        Base = TrajectoryBF(T, &Altitude, &Downrange);
        Ahead = TrajectoryBF(T + 1.0);
        Axis = MissionTime < 3.0 ? SiteUp : (Ahead - Base).Normalized();
    }
    if (Axis.Length() < 0.5) { Axis = SiteUp; }
    const FAstroVector3d LocalUp = Base.Normalized();
    const FAstroVector3d Side = Axis.Cross(LocalUp).Length() > 1e-3 ? Axis.Cross(LocalUp).Normalized() : SiteNorth;
    Status.MissionSeconds = MissionTime;
    Status.AltitudeKm = Altitude / 1000.0;
    Status.DownrangeKm = Downrange / 1000.0;
    // Inertial speed: over-the-ground speed plus Earth's rotation at the site.
    const double Ground = (Ahead - Base).Length();
    Status.SpeedKmS = (Ground + 465.1 * FMath::Sqrt(1.0 - FMath::Square(SiteUp.Z)) * FMath::SmoothStep(0.0, VehicleSECO, T)) / 1000.0;
    if (bPilotFlight)
    {
        Status.SpeedKmS = FMath::Sqrt(PVh * PVh + PVx * PVx) / 1000.0;
    }

    // Vehicle frame in body-fixed coordinates: X = Side (EngineRotation's hint), Y = Axis x Side
    // with the engine's handedness, Z = Axis.
    const FQuat RocketRot = EngineRotation(Sim, Axis, Side, true);
    FAstroVector3d SideY = Axis.Cross(Side);
    if (FVector::DotProduct(Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, SideY)), RocketRot.GetAxisY()) < 0.0)
    {
        SideY = SideY * -1.0;
    }
    auto LocalToBF = [&](const FVector& V) { return Side * V.X + SideY * V.Y + Axis * V.Z; };

    // Docking attitude: during the coast the craft turns its docking port toward the ship, about
    // its own centre (nothing to do for a capsule on the nose; the Shuttle orbiter turns its bay).
    double TurnAlpha = 0.0;
    if (Status.Phase == EAstroMissionPhase::Coast)
    {
        TurnAlpha = FMath::SmoothStep(0.0, CoastSeconds, PhaseSeconds);
    }
    else if (Status.Phase >= EAstroMissionPhase::Rendezvous)
    {
        TurnAlpha = 1.0;
    }
    const FQuat Turn = FQuat::Slerp(FQuat::Identity, FQuat::FindBetweenNormals(DockDirection.GetSafeNormal(), FVector::ZAxisVector), TurnAlpha);
    const FAstroVector3d VehicleBase = Base + LocalToBF(CraftCentreM) - LocalToBF(Turn.RotateVector(CraftCentreM));
    const FAstroVector3d DockBF = LocalToBF(Turn.RotateVector(DockPointM));

    // Ring ship waiting ahead in the same orbit; closes in during the rendezvous.
    double Gap = 2500.0;
    if (Status.Phase == EAstroMissionPhase::Rendezvous)
    {
        Gap = 0.3 + 2500.0 * FMath::Square(1.0 - FMath::SmoothStep(0.0, 1.0, PhaseSeconds / RendezvousSeconds));
    }
    else if (Status.Phase == EAstroMissionPhase::Docked)
    {
        Gap = 0.3;
    }
    FAstroVector3d ShipCentre = VehicleBase + DockBF + Axis * (Gap + AstroRingShipDockOffset());
    FAstroVector3d CapsuleBase = VehicleBase;
    if (bPiloted && Status.Phase >= EAstroMissionPhase::Coast && Status.Phase <= EAstroMissionPhase::Docked)
    {
        ShipCentre = VehicleBase + DockBF + Axis * (PilotShipAhead + AstroRingShipDockOffset());
        CapsuleBase = VehicleBase + Axis * DockR.X + Side * DockR.Y + LocalUp * DockR.Z;
    }
    // Camera first: the actors below are placed in the frame it sets up (placing them
    // before moving the origin left them hundreds of metres behind at ascent speeds).
    // It frames the whole stack, then the craft once the first stage has gone.
    const double FirstSep = Rocket->GetFirstSeparation();
    const double CraftBlend = FirstSep < 0.0 ? 1.0 : FMath::SmoothStep(FirstSep, FirstSep + 20.0, MissionTime);
    const FVector MidLocal = FMath::Lerp(FVector(0, 0, VehicleHeight * 0.45), CraftCentreM, CraftBlend);
    const FAstroVector3d RocketMid = CapsuleBase + LocalToBF(Turn.RotateVector(MidLocal));
    const double K = FMath::Clamp(VehicleHeight / 62.0, 0.8, 1.8); // camera distances scale with the vehicle
    const double KCraft = FMath::Clamp(Rocket->GetCraftSizeM() / 28.0, 0.5, K); // ... and with the craft, in orbit
    FAstroVector3d Cam, Look;
    // Close on the engines for ignition, out of the flame's way.
    const FAstroVector3d TowerDir = SiteNorth * FMath::Cos(Rocket->GetTowerAzimuth()) + SiteEast * FMath::Sin(Rocket->GetTowerAzimuth());
    // The flame trench runs north-south, so this camera stands to the east or west (the sunny side).
    const FAstroVector3d BaseSide = SiteEast * (CameraSide.Dot(SiteEast) >= 0.0 ? 0.80 : -0.80) - TowerDir * 0.60;
    const FAstroVector3d BaseCam = SiteUp * (GroundRadius + DeckHeight + 6.0) + BaseSide * (52.0 * K);
    double Shake = 0.0; // metres of apparent sway at the subject
    const FAstroVector3d GroundCam = SiteUp * (GroundRadius + 9.0) + CameraSide * (290.0 * K);
    const FAstroVector3d ChaseAcross = Side * (Side.Dot(SiteEast.Cross(SiteUp)) >= 0.0 ? ChaseSide : -ChaseSide);
    if (Status.Phase == EAstroMissionPhase::Countdown)
    {
        const bool bIgnition = MissionTime > -4.5 && !bPilotAscent;
        const bool bWalkout = MissionTime < -CountdownSeconds;
        SetShot(bWalkout ? 7 : bIgnition ? 1 : 0);
        Cam = bIgnition ? BaseCam : GroundCam;
        Look = SiteUp * (GroundRadius + DeckHeight + (bIgnition ? 5.0 : VehicleHeight * 0.5));
        Shake = bIgnition ? 0.10 * FMath::Clamp(MissionTime + 3.0, 0.0, 3.0) : 0.0;
        if (bWalkout)
        {
            // The crew walk out toward the camera, their rocket behind them.
            const double Out = CrewWalkFrom + CrewWalkSpeed * PhaseSeconds;
            const FAstroVector3d Lane = SiteUp.Cross(CameraSide);
            const double Close = FMath::SmoothStep(0.0, WalkoutSeconds, PhaseSeconds);
            Cam = SiteUp * (CrewGround() + 1.15) + CameraSide * (Out + FMath::Lerp(8.5, 4.2, Close)) + Lane * FMath::Lerp(2.4, -0.7, Close);
            Look = SiteUp * (CrewGround() + FMath::Lerp(2.7, 1.75, Close)) + CameraSide * Out - Lane * FMath::Lerp(1.5, 1.0, Close); // right of the caption
        }
    }
    else if (Status.Phase == EAstroMissionPhase::Ascent)
    {
        const double PullBack = (bStageSeparated && MissionTime < FirstSep + 40.0 ? 110.0 : 55.0) * K;
        const FAstroVector3d Chase = RocketMid - Axis * PullBack + ChaseAcross * (140.0 * K) + LocalUp * (25.0 * K);
        const double Blend = FMath::SmoothStep(9.0, 17.0, RealSinceLiftoff);
        if (RealSinceLiftoff < 3.2 && !bPilotAscent)
        {
            // Still at the pad as the engines climb out of the picture.
            SetShot(1);
            Cam = BaseCam;
            Look = SiteUp * (GroundRadius + DeckHeight + 5.0) + (Base - TrajectoryBF(0.0)) * 0.8;
            Shake = 0.3;
        }
        else if (!bPilotAscent && FirstSep > 60.0 && MissionTime > FirstSep - 7.0 && MissionTime < FirstSep + 7.0)
        {
            // Camera on the vehicle looking back down it: the boosters fall away over the Earth.
            SetShot(3);
            const double Out = ChaseAcross.Dot(Side) >= 0.0 ? 1.0 : -1.0;
            Cam = CapsuleBase + LocalToBF(FVector(Out * VehicleHeight * 0.17, 0, VehicleHeight * 0.66));
            Look = CapsuleBase + LocalToBF(FVector(Out * 2.0, 0, 0));
            Shake = 0.12;
        }
        else
        {
            // Ground camera first (the vehicle clears the tower), then a chase camera.
            SetShot(2);
            Cam = GroundCam + (Chase - GroundCam) * Blend;
            Look = RocketMid + Axis * (20.0 * Blend);
            Shake = 0.5 * FMath::Exp(-RealSinceLiftoff / 5.0);
        }
    }
    else if (Status.Phase == EAstroMissionPhase::Coast || Status.Phase == EAstroMissionPhase::Rendezvous)
    {
        const double Sunward = ChaseAcross.Dot(Side) >= 0.0 ? 1.0 : -1.0;
        if (!bPiloted && Status.Phase == EAstroMissionPhase::Rendezvous && PhaseSeconds < 7.0)
        {
            // Meet the ship first: a slow pass along its sunlit side, the capsule closing in beyond it.
            SetShot(6);
            const double A = -0.55 + 0.085 * PhaseSeconds;
            Look = ShipCentre + Axis * 60.0;
            Cam = Look + (Side * (Sunward * FMath::Cos(A)) + Axis * FMath::Sin(A) + LocalUp * 0.30) * 430.0;
        }
        else
        {
            // Ride just behind the craft, looking ahead at the ship as it grows.
            SetShot(4);
            Cam = RocketMid - Axis * (70.0 * KCraft) + Side * (Sunward * 30.0 * KCraft) + LocalUp * (16.0 * KCraft);
            Look = ShipCentre;
        }
    }
    else // Docked: close on the port, then pulling back to show the whole station
    {
        const bool bOutside = PhaseSeconds < EvaSeconds;
        SetShot(bOutside ? 8 : 5);
        const double Since = FMath::Max(PhaseSeconds - EvaSeconds, 0.0);
        const double Pull = FMath::SmoothStep(2.0, 16.0, Since);
        const double A = Since * 0.12;
        const FAstroVector3d Port = ShipCentre - Axis * AstroRingShipDockOffset();
        Look = Port + (ShipCentre - Axis * -70.0 - Port) * Pull; // the ship's middle is 70 m behind its ring
        Cam = Look + (Side * FMath::Cos(A) + LocalUp * 0.4 + Axis * (FMath::Sin(A) * 0.6 - 0.3)) * FMath::Lerp(60.0 + 90.0 * KCraft, 640.0, Pull);
        if (bOutside)
        {
            // Two of Odyssey's crew at work by the port, the ship and the Earth beyond them.
            const double Sunward = ChaseAcross.Dot(Side) >= 0.0 ? 1.0 : -1.0;
            const FAstroVector3d Worker = Port + Axis * 9.0 + Side * (Sunward * 11.0) + LocalUp * 3.0;
            const double Orbit = 0.35 + 0.035 * PhaseSeconds;
            Look = Worker + Axis * 1.3 + LocalUp * 0.9;
            Cam = Look + (Side * (Sunward * FMath::Cos(Orbit)) - Axis * FMath::Sin(Orbit) + LocalUp * 0.22) * 5.2;
        }
    }
    if (Shake > 0.0)
    {
        const double S = GetWorld()->GetRealTimeSeconds();
        Look = Look + LocalUp * (Shake * (FMath::Sin(S * 61.0) * 0.6 + FMath::Sin(S * 37.0) * 0.4)) + Side * (Shake * FMath::Sin(S * 47.0) * 0.7);
    }
    PlaceCamera(Sim, Cam, Look);
    UpdateCrew(Sim, ShipCentre, Axis, Side * (ChaseAcross.Dot(Side) >= 0.0 ? 1.0 : -1.0), LocalUp, White);
    UpdateEarthshine(Sim, LocalUp, Altitude, true);
    Rocket->SetPadTransform(ToEngine(Sim, SiteUp * GroundRadius), EngineRotation(Sim, SiteUp, SiteNorth, true));
    Rocket->SetPadVisible(Altitude < 60000.0);
    Rocket->SetRocketTransform(ToEngine(Sim, CapsuleBase), RocketRot * Turn);

    // Staging from the vehicle's data: each group separates at its time (piloted: with the first
    // stage when you stage, the rest above 110 km), then falls away on its own path.
    GroupSep.SetNum(Rocket->NumGroups());
    for (int32 i = 0; i < Rocket->NumGroups(); ++i)
    {
        const double SepAt = Rocket->GroupSeparateAt(i);
        FGroupSeparation& G = GroupSep[i];
        if (!Rocket->IsGroupSeparated(i) && SepAt >= 0.0)
        {
            const bool bFirst = SepAt <= FirstSep + 1e-3;
            const bool bGo = bPilotAscent ? (bFirst ? PStage >= 2 : PH > 110000.0) : MissionTime >= SepAt;
            if (bGo)
            {
                Rocket->SeparateGroup(i);
                G.Time = MissionTime;
                G.Base = CapsuleBase;
                G.Velocity = Ahead - Base;
                G.Push = LocalToBF(Rocket->GroupPushMS(i));
                G.Rotation = RocketRot * Turn;
                bStageSeparated = bStageSeparated || bFirst;
            }
        }
        if (Rocket->IsGroupSeparated(i))
        {
            const double Dt = MissionTime - G.Time;
            const FName Name = Rocket->GroupName(i);
            FAstroVector3d Pos = G.Base + G.Velocity * Dt + G.Push * Dt;
            double TumbleDegS = 4.0;
            if (Name == TEXT("Escape"))
            {
                // The escape tower's jettison motor carries it ahead and aside, then it falls behind.
                Pos = Pos + Axis * (12.0 * Dt - 3.0 * Dt * Dt) + Side * (4.0 * Dt) - LocalUp * (4.5 * Dt * Dt);
                TumbleDegS = 20.0;
            }
            else if (Name == TEXT("Fairing"))
            {
                Pos = Pos - Axis * (7.5 * Dt * Dt) + Side * (3.0 * Dt);
                TumbleDegS = 25.0;
            }
            else
            {
                // Spent stages drop behind: the craft keeps accelerating, they only fall.
                Pos = Pos - Axis * (6.0 * Dt * Dt) - LocalUp * (4.5 * Dt * Dt);
            }
            const FQuat Tumble = FQuat(Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, Side)), FMath::DegreesToRadians(Dt * TumbleDegS));
            if (SepAt >= VehicleSECO)
            {
                // Both coast in the same orbit: only the springs' push drives them apart.
                Rocket->SetGroupTransform(i, ToEngine(Sim, Base + G.Push * Dt), RocketRot);
            }
            else
            {
                Rocket->SetGroupTransform(i, ToEngine(Sim, Pos), Tumble * G.Rotation);
            }
            Rocket->SetGroupVisible(i, Dt < 60.0);
        }
    }
    const float Vacuum = static_cast<float>(FMath::Clamp(Altitude / 40000.0, 0.0, 1.0));
    if (bPilotAscent)
    {
        const bool bBurning = Status.Phase == EAstroMissionPhase::Ascent;
        const float S1 = bBurning && PStage == 1 && PUsed1 < Stage1Burn ? static_cast<float>(PThrottle) : 0.0f;
        const float S2 = bBurning && PStage == 2 && bPIgnited2 && PUsed2 < Stage2Burn ? static_cast<float>(PThrottle) : 0.0f;
        Rocket->SetThrustByStage(S1, S2, Vacuum, White);
    }
    else
    {
        // Main engines light a few seconds early, as real ones do, and hold the vehicle down.
        const bool bHeld = Status.Phase == EAstroMissionPhase::Countdown && MissionTime > -3.0;
        Rocket->SetThrust(bHeld ? 0.01 : MissionTime, bHeld ? static_cast<float>((MissionTime + 3.0) / 3.0) : Status.Phase == EAstroMissionPhase::Ascent ? 1.0f : 0.0f, Vacuum, White);
    }
    if (Smoke.IsValid())
    {
        const float Dt = GetWorld()->GetDeltaSeconds();
        const double Lit = Status.Phase == EAstroMissionPhase::Countdown ? FMath::Clamp((MissionTime + 3.0) / 2.0, 0.0, 1.0)
                         : Status.Phase == EAstroMissionPhase::Ascent ? FMath::Clamp(1.0 - Altitude / 420.0, 0.0, 1.0) : 0.0;
        Smoke->EmitGround(Dt, static_cast<float>(Lit));
        double TrailSize = 0.0;
        float TrailWhite = 1.0f;
        if (Status.Phase == EAstroMissionPhase::Ascent && Altitude < 60000.0 && Rocket->GetTrail(MissionTime, TrailSize, TrailWhite))
        {
            Smoke->EmitTrail(CapsuleBase - Axis * (TrailSize * 3.0), Axis * -1.0, TrailSize, Altitude, TrailWhite);
        }
        else
        {
            Smoke->BreakTrail();
        }
        const int32 StarIndex = Sim->GetRegistry().GetStarIndex();
        const FAstroVector3d ToSunBF = Sim->GetRegistry().Get(Earth).GetOrientationAt(Sim->GetSimulation().GetSimSeconds()).Transposed()
            * (Sim->GetSimulation().GetBodyState(StarIndex).Position - Sim->GetSimulation().GetBodyState(Earth).Position).Normalized();
        const double Elevation = ToSunBF.Dot(LocalUp);
        const double SunLux = 128000.0 * FMath::SmoothStep(-0.05, 0.35, Elevation + Altitude / 200000.0);
        if (const AActor* View = ViewActorOf(GetWorld()))
        {
            Smoke->UpdatePuffs(Dt, [&](const FAstroVector3d& P) { return ToEngine(Sim, P); }, View->GetActorLocation(), View->GetActorRotation(),
                Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, ToSunBF)).GetSafeNormal(), SunLux, SunLux * 0.07 * FMath::Exp(-Altitude / 12000.0), White);
        }
    }

    Ship->SetActorHiddenInGame(Status.Phase < EAstroMissionPhase::Coast);
    Ship->SetShipTransform(ToEngine(Sim, ShipCentre), EngineRotation(Sim, Axis * -1.0, LocalUp, false));
    Ship->SetEngines(0.0f, White);
    Rocket->SetUpperVisible(true);

}

double UAstroMissionSubsystem::CrewGround() const
{
    return GroundRadius + 0.33; // the launch complex's ground, flat out to 200 m
}

void UAstroMissionSubsystem::ClearCrew()
{
    for (const TWeakObjectPtr<AAstroCrewActor>& C : Crew)
    {
        if (C.IsValid()) { C->Destroy(); }
    }
    Crew.Reset();
    CrewScene = 0;
}

void UAstroMissionSubsystem::UpdateCrew(const UAstroSimulationSubsystem* Sim, const FAstroVector3d& ShipCentre, const FAstroVector3d& Axis,
    const FAstroVector3d& Sunward, const FAstroVector3d& LocalUp, double White)
{
    // 1: walking out at the pad, 2: working outside the ship. Built when a scene starts, gone when it ends.
    const int32 Scene = Status.Phase == EAstroMissionPhase::Countdown && MissionTime < -CountdownSeconds ? 1
        : Status.Phase == EAstroMissionPhase::Rendezvous || (Status.Phase == EAstroMissionPhase::Docked && PhaseSeconds < EvaSeconds + 20.0) ? 2 : 0;
    if (Scene != CrewScene)
    {
        ClearCrew();
        CrewScene = Scene;
        if (EvaSeconds > 0.0)
        {
            const int32 Walkers[] = { 0, 1, 2, 3 }, Workers[] = { 2, 3 };
            for (const int32 Person : Scene == 1 ? TArrayView<const int32>(Walkers) : Scene == 2 ? TArrayView<const int32>(Workers) : TArrayView<const int32>())
            {
                if (AAstroCrewActor* A = AAstroCrewActor::Spawn(GetWorld(), Person, Scene == 2))
                {
                    A->Play(Scene == 1 ? EAstroCrewAction::Walk : EAstroCrewAction::Drift, 0.41f * Person * (Scene == 1 ? 1.0f : 4.0f), 1.0f);
                    Crew.Add(A);
                }
            }
        }
    }
    const int32 StarIndex = Sim->GetRegistry().GetStarIndex();
    const FVector ToSun = Sim->SimToEngineDirection((Sim->GetSimulation().GetBodyState(StarIndex).Position - Sim->GetSimulation().GetBodyState(Earth).Position).Normalized());
    for (int32 i = 0; i < Crew.Num(); ++i)
    {
        if (!Crew[i].IsValid())
        {
            continue;
        }
        if (Scene == 1)
        {
            const double Across[] = { 0.45, -0.75, 1.65, -1.95 }, Back[] = { 0.0, 0.35, 0.9, 1.2 };
            const FAstroVector3d Lane = SiteUp.Cross(CameraSide);
            const FAstroVector3d Feet = SiteUp * CrewGround() + CameraSide * (CrewWalkFrom + CrewWalkSpeed * PhaseSeconds - Back[i]) + Lane * Across[i];
            const FVector Up = Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, SiteUp));
            Crew[i]->Place(ToEngine(Sim, Feet), Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, CameraSide)), Up);
            Crew[i]->SetSurroundings(Up, ToSun, FLinearColor(0.20f, 0.19f, 0.14f), FLinearColor(0.16f, 0.26f, 0.45f), White);
        }
        else
        {
            // Adrift on their jets, turning slowly; body axes tilted, since there is no floor here.
            const double T = GetWorld()->GetTimeSeconds() * 0.25 + i * 2.1;
            const FAstroVector3d Worker = ShipCentre - Axis * AstroRingShipDockOffset() + Axis * (9.0 + 2.7 * i) + Sunward * (11.0 - 1.4 * i) + LocalUp * (3.0 + 0.7 * i + 0.12 * FMath::Sin(T));
            const FAstroVector3d Up = (LocalUp + Axis * (i ? -0.35 : 0.22) + Sunward * (0.10 * FMath::Sin(T * 0.7))).Normalized();
            const FAstroVector3d Facing = Sunward * 0.9 + Axis * ((i ? -0.75 : -0.10) + 0.12 * FMath::Cos(T * 0.8));
            Crew[i]->Place(ToEngine(Sim, Worker), Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, Facing)), Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, Up)));
            Crew[i]->SetSurroundings(Sim->SimToEngineDirection(BodyFixedDirToSim(Sim, LocalUp)), ToSun, FLinearColor(0.14f, 0.22f, 0.36f), FLinearColor(0.004f, 0.004f, 0.006f), White);
        }
    }
}

void UAstroMissionSubsystem::SkipTo(double Seconds)
{
    if (Status.Phase == EAstroMissionPhase::Countdown || Status.Phase == EAstroMissionPhase::Ascent)
    {
        Status.Phase = EAstroMissionPhase::Ascent;
        MissionTime = FMath::Max(MissionTime, Seconds);
        RealSinceLiftoff = FMath::Max(RealSinceLiftoff, 30.0);
    }
}

void UAstroMissionSubsystem::SetShot(int32 InShot)
{
    if (Shot == InShot)
    {
        return;
    }
    Shot = InShot;
    if (const APlayerController* PC = GetWorld()->GetFirstPlayerController(); PC && PC->PlayerCameraManager)
    {
        PC->PlayerCameraManager->SetGameCameraCutThisFrame();
    }
}

double UAstroMissionSubsystem::AstroRingShipDockOffset()
{
    return AAstroRingShipActor::DockingPortX;
}

void UAstroMissionSubsystem::BeginDeparture()
{
    UAstroTravelSubsystem* Travel = UAstroTravelSubsystem::Get(this);
    if (!Travel)
    {
        Abort();
        return;
    }
    if (Rocket.IsValid())
    {
        ClearCrew();
        Rocket->SetActorHiddenInGame(true); // the capsule stays docked in the ship's port
    }
    UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    if (Sim->FindBodyIndex(Destination) == INDEX_NONE)
    {
        UAstroInterstellarSubsystem* Flight = UAstroInterstellarSubsystem::Get(this);
        Flight->OnPathApplied.RemoveAll(this);
        Flight->OnArrived.RemoveAll(this);
        Flight->OnPathApplied.AddUObject(this, &UAstroMissionSubsystem::UpdateShipInterstellar);
        Flight->OnArrived.AddUObject(this, &UAstroMissionSubsystem::HandleStarArrived);
        Status.Phase = EAstroMissionPhase::Departure;
        PhaseSeconds = 0.0;
        StarEvent = 0;
        if (!Flight->Begin(Destination))
        {
            Abort();
            return;
        }
        SetEvent(FString::Printf(TEXT("Main engines at 1 g. Next stop: %s, %.2f light-years."), *Flight->GetTarget().DisplayName,
            Flight->GetDistanceMeters() / 9.4607304725808e15));
        return;
    }
    Travel->OnPathApplied.RemoveAll(this);
    Travel->OnPathApplied.AddUObject(this, &UAstroMissionSubsystem::UpdateShipRidingAlong);
    Travel->OnTravelArrived.AddUniqueDynamic(this, &UAstroMissionSubsystem::HandleArrived);
    Status.Phase = EAstroMissionPhase::Departure;
    PhaseSeconds = 0.0;
    SetEvent(FString::Printf(TEXT("Main engines - %s departs for %s"), ShipName, *Destination.ToString()));
    if (!Travel->BeginTravelWithStyle(Destination, EAstroTravelStyle::RealFlight))
    {
        Abort();
    }
}

void UAstroMissionSubsystem::UpdateShipRidingAlong()
{
    // Chase view: the ship just ahead of and below the camera, pointing where the camera looks.
    UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    AActor* View = ViewActorOf(GetWorld());
    if (!Ship.IsValid() || !View || !Sim)
    {
        return;
    }
    // Nose first all the way (user decision 2026-12-26, no tail-first braking): main engines for the
    // first half, then a glide in. The camera rides off its quarter and settles back on the
    // destination for the arrival.
    const UAstroTravelSubsystem* Travel = UAstroTravelSubsystem::Get(this);
    const double P = Travel ? Travel->GetProgress() : 0.0;
    const FQuat Course = View->GetActorQuat();
    const double Aside = FMath::SmoothStep(0.03, 0.16, P) * (1.0 - FMath::SmoothStep(0.80, 0.95, P));
    const FQuat Q = Course * FRotator(-7.0 * Aside, (30.0 - 12.0 * P) * Aside, 0.0).Quaternion();
    View->SetActorRotation(Q);
    // Nearly stopped, she eases off the line of approach as she settles into orbit.
    const double Broadside = FMath::SmoothStep(0.93, 1.0, P);
    const FQuat Attitude = Course * FQuat(FVector::ZAxisVector, -0.6 * Broadside);
    const FVector Pos = View->GetActorLocation() + Q.RotateVector(FMath::Lerp(FVector(1000.0, 150.0 * Broadside, -190.0), FVector(760.0, -60.0, -70.0), Aside) * 100.0);
    Ship->SetActorHiddenInGame(false);
    Ship->SetShipTransform(Pos, Attitude);
    // Lit once she has swung onto the course (the first 12%), out at the midpoint.
    const double Boost = FMath::SmoothStep(0.06, 0.13, P) * (1.0 - FMath::SmoothStep(0.46, 0.54, P));
    Ship->SetEngines(static_cast<float>(Boost), ExposureWhite(Sim));
    Status.PhaseText = FString::Printf(TEXT("%s en route to %s"), ShipName, *Destination.ToString());
    Status.SpeedKmS = Travel ? Travel->GetSpeedMetersPerSecond() / 1000.0 : 0.0;
    Status.PilotText = bPiloted ? TEXT("W / S: main engine throttle (faster / slower cruise)") : FString();
}

void UAstroMissionSubsystem::SetFillLight(const FVector& Direction, double Lux, const FLinearColor& Colour)
{
    if (EnsureFillLight())
    {
        UDirectionalLightComponent* L = Earthshine->GetComponent();
        L->SetLightColor(Colour);
        L->SetIntensity(static_cast<float>(Lux));
        Earthshine->SetActorRotation(Direction.Rotation());
    }
}

void UAstroMissionSubsystem::UpdateShipInterstellar()
{
    UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    const UAstroInterstellarSubsystem* Flight = UAstroInterstellarSubsystem::Get(this);
    AActor* View = ViewActorOf(GetWorld());
    if (!Ship.IsValid() || !View || !Sim || !Flight)
    {
        return;
    }
    // The ship points along the flight, nose first, from start to finish; the camera keeps its
    // distance and circles it.
    const FVector Forward = Sim->SimToEngineDirection(Flight->GetHeading()).GetSafeNormal();
    const FQuat Course = FRotationMatrix::MakeFromXZ(Forward, FVector::UpVector).ToQuat();
    const FQuat Q = View->GetActorQuat();
    Ship->SetActorHiddenInGame(false);
    Ship->SetShipTransform(View->GetActorLocation() + Q.RotateVector(FVector(1000.0, 0.0, -150.0) * 100.0), Course);
    const double White = ExposureWhite(Sim);
    Ship->SetEngines(static_cast<float>(Flight->GetEnginePower()), White);

    // Near a star it lights the ship; between them a soft key light from over the shoulder.
    const FBodyRegistry& Registry = Sim->GetRegistry();
    const double D = (Sim->GetSimulation().GetBodyState(Registry.GetStarIndex()).Position - Sim->GetRenderOrigin()).Length();
    const double Lux = Registry.Get(Registry.GetStarIndex()).LuminosityWatts / (4.0 * AstroConstants::Pi * D * D) * 93.0;
    const double Deep = FMath::Clamp(1.0 - Lux / 5.0, 0.0, 1.0);
    SetFillLight(Q.RotateVector(FVector(0.62, 0.55, -0.56)), White * (0.12 + 0.95 * Deep), FLinearColor(0.86f, 0.91f, 1.0f));

    // What to look at, as it happens.
    const Relativity::FTripState& S = Flight->GetState();
    const double P = S.ProperSeconds / FMath::Max(Flight->GetTotalProperSeconds(), 1.0);
    static const TCHAR* const Notes[] = {
        TEXT("Behind you the Sun is already just the brightest star."),
        TEXT("Look ahead: the stars are drawing together. At this speed their light comes at you from the front, like rain on a windscreen."),
        TEXT("Stars ahead turn blue and stars behind turn red: their light waves are squeezed and stretched by your speed."),
        TEXT("Halfway. Main engines off: slowing down takes as long as speeding up did."),
        TEXT("Slowing down: the sky spreads back out to normal."),
    };
    const double At[] = { 0.0, S.Beta > 0.3 ? 0.0 : 2.0, S.Beta > 0.72 ? 0.0 : 2.0, 0.485, 0.72 };
    const bool bGone = Sim->GetRenderOrigin().Length() > 2.0e15 || P > 0.1;
    if (StarEvent < static_cast<int32>(UE_ARRAY_COUNT(Notes)) && bGone && P >= At[StarEvent] && EventTimer < 1.5)
    {
        SetEvent(Notes[StarEvent]);
        ++StarEvent;
    }
    // Don't fall behind on short trips.
    while (StarEvent < 3 && P >= 0.485) { ++StarEvent; }

    Status.PhaseText = FString::Printf(TEXT("%s bound for %s"), ShipName, *Flight->GetTarget().DisplayName);
    Status.SpeedKmS = S.Beta * 299792.458;
    Status.PilotText.Reset(); // the HUD's flight instruments (UAstroHUDWidget::InterstellarText)
}

void UAstroMissionSubsystem::HandleStarArrived(FName BodyID)
{
    UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    UAstroInterstellarSubsystem* Flight = UAstroInterstellarSubsystem::Get(this);
    Flight->OnPathApplied.RemoveAll(this);
    Flight->OnArrived.RemoveAll(this);
    SetFillLight(FVector::DownVector, 0.0, FLinearColor::White);
    if (!Sim || !Ship.IsValid() || Sim->FindBodyIndex(BodyID) == INDEX_NONE)
    {
        return;
    }
    Destination = BodyID;
    HandleArrived(BodyID);
    const FAstroStarSystemInfo& System = Sim->GetSystem();
    SetEvent(Sim->IsHomeSystem()
        ? FString::Printf(TEXT("Home. %.1f years have passed on Earth since you left; you have aged %.1f."), Flight->GetTotalCoordinateSeconds() / 3.15576e7, Flight->GetTotalProperSeconds() / 3.15576e7)
        : FString::Printf(TEXT("%s. You have aged %.1f years; on Earth %.1f have passed. Find the Sun in this sky."), *System.DisplayName,
            Flight->GetTotalProperSeconds() / 3.15576e7, Flight->GetTotalCoordinateSeconds() / 3.15576e7));
    EventTimer = 14.0;
}

void UAstroMissionSubsystem::HandleArrived(FName BodyID)
{
    UAstroTravelSubsystem* Travel = UAstroTravelSubsystem::Get(this);
    if (Travel)
    {
        Travel->OnPathApplied.RemoveAll(this);
        Travel->OnTravelArrived.RemoveDynamic(this, &UAstroMissionSubsystem::HandleArrived);
    }
    UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    if (!Sim || !Ship.IsValid())
    {
        return;
    }
    // Freeze the ship's arrival pose relative to the destination.
    const int32 Body = Sim->FindBodyIndex(Destination);
    const FAstroVector3d ShipSim = Sim->EngineToSimPosition(Ship->GetActorLocation());
    ParkedOffset = ShipSim - Sim->GetSimulation().GetBodyState(Body).Position;
    ParkedBasis = FAstroMatrix3d::FromColumns(Sim->EngineToSimDirection(Ship->GetActorForwardVector()),
        Sim->EngineToSimDirection(Ship->GetActorRightVector()), Sim->EngineToSimDirection(Ship->GetActorUpVector()));
    Status.Phase = EAstroMissionPhase::Parked;
    SetEvent(FString::Printf(TEXT("%s has arrived at %s"), ShipName, *Destination.ToString()));
}
