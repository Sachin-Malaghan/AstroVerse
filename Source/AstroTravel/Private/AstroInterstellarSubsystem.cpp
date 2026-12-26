// See CLAUDE.md "Interstellar".
#include "AstroInterstellarSubsystem.h"
#include "AstroSimulationSubsystem.h"
#include "AstroStarCatalog.h"
#include "Engine/World.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "HAL/IConsoleManager.h"
#include "Math/AstroConstants.h"
#include "TimeController.h"

DEFINE_LOG_CATEGORY_STATIC(LogAstroInterstellar, Log, All);

static TAutoConsoleVariable<float> CVarInterstellarSeconds(
    TEXT("astro.Star.FlightSeconds"), 72.0f, TEXT("Screen time of an interstellar flight (s)."));

namespace
{
    constexpr int32 ClockSamples = 2048;
    constexpr double RampSeconds = 15.0;   // departure / arrival played near human speed, then faster
    constexpr double StartRate = 400.0;    // on-board seconds per real second at either end

    AActor* ViewActorOf(UWorld* World)
    {
        APlayerController* PC = World ? World->GetFirstPlayerController() : nullptr;
        return PC ? (PC->GetPawn() ? static_cast<AActor*>(PC->GetPawn()) : PC->GetViewTarget()) : nullptr;
    }

    FAstroVector3d AnyPerpendicular(const FAstroVector3d& N)
    {
        const FAstroVector3d P = N.Cross(FMath::Abs(N.Z) < 0.9 ? FAstroVector3d(0, 0, 1) : FAstroVector3d(1, 0, 0));
        return P.Normalized();
    }

    // Unit vector across N, on the side the light comes from.
    FAstroVector3d LitSide(const FAstroVector3d& ToStar, const FAstroVector3d& N)
    {
        const FAstroVector3d Across = ToStar - N * ToStar.Dot(N);
        return Across.Length() > 0.05 ? Across.Normalized() : AnyPerpendicular(N);
    }
}

bool UAstroInterstellarSubsystem::ShouldCreateSubsystem(UObject* Outer) const
{
    const UWorld* World = Cast<UWorld>(Outer);
    return World && (World->WorldType == EWorldType::Game || World->WorldType == EWorldType::PIE);
}

UAstroInterstellarSubsystem* UAstroInterstellarSubsystem::Get(const UObject* WorldContext)
{
    const UWorld* World = WorldContext ? WorldContext->GetWorld() : nullptr;
    return World ? World->GetSubsystem<UAstroInterstellarSubsystem>() : nullptr;
}

TStatId UAstroInterstellarSubsystem::GetStatId() const
{
    RETURN_QUICK_DECLARE_CYCLE_STAT(UAstroInterstellarSubsystem, STATGROUP_Tickables);
}

void UAstroInterstellarSubsystem::Estimate(const UObject* WorldContext, const FAstroStarSystemInfo& To, double& OutLightYears, double& OutCrewYears, double& OutEarthYears)
{
    const UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(WorldContext);
    const double Parsecs = (To.PositionPc - (Sim ? Sim->GetSystem().PositionPc : FAstroVector3d())).Length();
    const double Meters = Parsecs * FAstroStarCatalog::MetersPerParsec;
    OutLightYears = Parsecs * FAstroStarCatalog::LightYearsPerParsec;
    OutCrewYears = Relativity::TripProperSeconds(Meters, Acceleration) / AstroConstants::SecondsPerJulianYear;
    OutEarthYears = Relativity::TripCoordinateSeconds(Meters, Acceleration) / AstroConstants::SecondsPerJulianYear;
}

bool UAstroInterstellarSubsystem::Begin(FName SystemID)
{
    UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    AActor* View = ViewActorOf(GetWorld());
    FAstroStarSystemInfo To;
    if (bFlying || !Sim || !Sim->IsReady() || !View || !FAstroStarSystems::Resolve(SystemID, To) || To.SystemID == Sim->GetSystem().SystemID)
    {
        return false;
    }
    if (const FAstroStarName* Name = FAstroStarCatalog::Get().FindName(To.StarIndex); Name && !Name->bDistanceKnown)
    {
        UE_LOG(LogAstroInterstellar, Warning, TEXT("%s: distance never measured, can't plan a flight"), *To.DisplayName);
        return false;
    }
    Target = To;
    const FAstroVector3d Offset = (Target.PositionPc - Sim->GetSystem().PositionPc) * FAstroStarCatalog::MetersPerParsec;
    Distance = Offset.Length();
    Heading = Offset / Distance;
    TotalProper = Relativity::TripProperSeconds(Distance, Acceleration);
    TotalCoordinate = Relativity::TripCoordinateSeconds(Distance, Acceleration);

    // Departure: just short of the nearest planet, passing over its lit side - a last look at it.
    const FBodyRegistry& Registry = Sim->GetRegistry();
    const FAstroVector3d Eye = Sim->EngineToSimPosition(View->GetActorLocation());
    int32 Near = Registry.GetStarIndex();
    double NearRatio = TNumericLimits<double>::Max();
    for (int32 i = 0; i < Registry.Num(); ++i)
    {
        const double Ratio = (Sim->GetSimulation().GetBodyState(i).Position - Eye).Length() / Registry.Get(i).EquatorialRadiusMeters;
        if (Ratio < NearRatio) { NearRatio = Ratio; Near = i; }
    }
    const FAstroVector3d BodyPos = Sim->GetSimulation().GetBodyState(Near).Position;
    const double R = Registry.Get(Near).EquatorialRadiusMeters;
    if (Near != Registry.GetStarIndex())
    {
        const FAstroVector3d ToStar = (Sim->GetSimulation().GetBodyState(Registry.GetStarIndex()).Position - BodyPos).Normalized();
        StartLocal = BodyPos - Heading * (R * 3.2) + LitSide(ToStar, Heading) * (R * 1.75);
    }
    else
    {
        StartLocal = BodyPos + AnyPerpendicular(Heading) * FMath::Max((Eye - BodyPos).Length(), R * 30.0);
    }

    StartRotation = View->GetActorQuat();
    LookOffset = FVector2D::ZeroVector;
    SinceLook = 100.0;
    Pace = 1.0;
    ScreenTime = 0.0;
    BuildClock();
    if (UTimeController* Time = UTimeController::Get(this))
    {
        DepartureSim = Time->GetSimulatedEpoch();
        Time->Pause(); // the voyage keeps its own clocks
    }
    bInTarget = false;
    bFlying = true;
    State = Relativity::TripAt(Distance, Acceleration, 0.0);
    UE_LOG(LogAstroInterstellar, Display, TEXT("Leaving %s for %s: %.2f ly, crew %.2f y, Earth %.2f y, top speed %.5f c"),
        *Sim->GetSystem().DisplayName, *Target.DisplayName, Distance / FAstroStarCatalog::MetersPerParsec * FAstroStarCatalog::LightYearsPerParsec,
        TotalProper / AstroConstants::SecondsPerJulianYear, TotalCoordinate / AstroConstants::SecondsPerJulianYear,
        Relativity::TripAt(Distance, Acceleration, 0.5 * TotalProper).Beta);
    return true;
}

void UAstroInterstellarSubsystem::BuildClock()
{
    // Playback rate: StartRate at the ends, ramping (in log) to a cruise rate that makes the
    // on-board time add up. Tabulated, then scaled by bisection on the cruise rate.
    Duration = FMath::Max(static_cast<double>(CVarInterstellarSeconds.GetValueOnGameThread()), 2.2 * RampSeconds);
    const double Dt = Duration / (ClockSamples - 1);
    auto Fill = [&](double Cruise)
    {
        Clock.SetNum(ClockSamples);
        Clock[0] = 0.0;
        for (int32 i = 1; i < ClockSamples; ++i)
        {
            const double T = (i - 0.5) * Dt;
            const double W = FMath::SmoothStep(0.0, RampSeconds, FMath::Min(T, Duration - T));
            Clock[i] = Clock[i - 1] + FMath::Exp(FMath::Lerp(FMath::Loge(StartRate), FMath::Loge(Cruise), W)) * Dt;
        }
        return Clock.Last();
    };
    double Lo = StartRate, Hi = 1.0e12;
    for (int32 k = 0; k < 80; ++k)
    {
        const double Mid = FMath::Sqrt(Lo * Hi);
        (Fill(Mid) < TotalProper ? Lo : Hi) = Mid;
    }
    const double Scale = TotalProper / Fill(FMath::Sqrt(Lo * Hi));
    for (double& C : Clock) { C *= Scale; }
}

double UAstroInterstellarSubsystem::ProperAt(double Seconds) const
{
    const double X = FMath::Clamp(Seconds / Duration, 0.0, 1.0) * (ClockSamples - 1);
    const int32 I = FMath::Min(FMath::FloorToInt32(X), ClockSamples - 2);
    return FMath::Lerp(Clock[I], Clock[I + 1], X - I);
}

double UAstroInterstellarSubsystem::GetFlip() const
{
    return FMath::SmoothStep(-3.5, 3.5, ScreenTime - 0.5 * Duration) * 2.0 - 1.0;
}

double UAstroInterstellarSubsystem::GetEnginePower() const
{
    const double Off = FMath::Clamp((FMath::Abs(ScreenTime - 0.5 * Duration) - 3.6) / 1.2, 0.0, 1.0);
    return Off * FMath::Clamp(ScreenTime / 2.0, 0.0, 1.0) * FMath::Clamp((Duration - ScreenTime) / 1.5, 0.0, 1.0);
}

void UAstroInterstellarSubsystem::AddLook(const FVector2D& Delta)
{
    if (!Delta.IsNearlyZero())
    {
        LookOffset.X = FMath::UnwindDegrees(LookOffset.X + Delta.X * 0.12);
        LookOffset.Y = FMath::Clamp(LookOffset.Y + Delta.Y * 0.12, -85.0, 85.0);
        SinceLook = 0.0;
    }
}

void UAstroInterstellarSubsystem::Tick(float DeltaTime)
{
    Super::Tick(DeltaTime);
    if (!bFlying)
    {
        return;
    }
    const double Before = ProperAt(ScreenTime);
    ScreenTime = FMath::Min(ScreenTime + DeltaTime * Pace, Duration);
    Pace = 1.0;
    // A look around eases back to the flight view after a while.
    SinceLook += DeltaTime;
    if (SinceLook > 6.0)
    {
        LookOffset *= FMath::Exp(-0.8 * DeltaTime);
    }
    const double Proper = ProperAt(ScreenTime);
    PlaybackRate = (Proper - Before) / FMath::Max(static_cast<double>(DeltaTime), 1e-4);
    State = Relativity::TripAt(Distance, Acceleration, Proper);
    if (!bInTarget && Proper >= 0.5 * TotalProper)
    {
        EnterTargetSystem();
    }
    Apply();
    if (ScreenTime >= Duration)
    {
        Arrive();
    }
}

void UAstroInterstellarSubsystem::EnterTargetSystem()
{
    UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    if (UTimeController* Time = UTimeController::Get(this))
    {
        // The clock stays paused at the arrival date, so the arrival point is where the planet is.
        Time->JumpToSimSeconds(DepartureSim + TotalCoordinate);
        Time->Pause();
    }
    Sim->LoadStarSystem(Target.SystemID);
    bInTarget = true;

    const FBodyRegistry& Registry = Sim->GetRegistry();
    ArrivalBody = FAstroStarSystems::ArrivalPlanet(Target.SystemID);
    int32 Body = Sim->FindBodyIndex(ArrivalBody);
    if (Body == INDEX_NONE)
    {
        Body = Registry.GetStarIndex();
        ArrivalBody = Registry.Get(Body).BodyID;
    }
    const FAstroVector3d BodyPos = Sim->GetSimulation().GetBodyState(Body).Position;
    const double R = Registry.Get(Body).EquatorialRadiusMeters;
    if (Body == Registry.GetStarIndex())
    {
        EndLocal = BodyPos - Heading * (R * 22.0) + AnyPerpendicular(Heading) * (R * 7.0);
    }
    else
    {
        // Stop short of the planet, off toward its lit side.
        const FAstroVector3d ToStar = (Sim->GetSimulation().GetBodyState(Registry.GetStarIndex()).Position - BodyPos).Normalized();
        EndLocal = BodyPos - Heading * (R * 3.4) + LitSide(ToStar, Heading) * (R * 2.4);
    }
}

void UAstroInterstellarSubsystem::Apply()
{
    UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    AActor* View = ViewActorOf(GetWorld());
    if (!Sim || !View)
    {
        return;
    }
    // Measured from the nearer star, so positions stay exact at both ends.
    Sim->SetRenderOrigin(bInTarget ? EndLocal - Heading * State.RemainingMeters : StartLocal + Heading * State.TravelledMeters);
    Sim->SetObserverBeta(Heading * State.Beta);
    View->SetActorLocation(FVector::ZeroVector);

    // Look where we're going; swing round the ship to watch the flip; the user can look anywhere.
    const FVector Forward = Sim->SimToEngineDirection(Heading).GetSafeNormal();
    const FQuat Ahead = FRotationMatrix::MakeFromXZ(Forward, FVector::UpVector).ToQuat();
    const double Mid = ScreenTime - 0.5 * Duration;
    // Not too far round: at this speed everything is ahead, and the sides of the sky are dark.
    const double Swing = 34.0 * FMath::SmoothStep(-11.0, -4.0, Mid) * (1.0 - FMath::SmoothStep(5.0, 13.0, Mid));
    const FQuat Look = Ahead * FQuat(FRotator(LookOffset.Y - Swing * 0.12, LookOffset.X + Swing, 0.0));
    View->SetActorRotation(FQuat::Slerp(StartRotation, Look, FMath::SmoothStep(0.0, 1.5, ScreenTime)));
    OnPathApplied.Broadcast();
}

void UAstroInterstellarSubsystem::Arrive()
{
    UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    bFlying = false;
    if (Sim)
    {
        Sim->SetObserverBeta(FAstroVector3d());
        const int32 Body = Sim->FindBodyIndex(ArrivalBody);
        if (Body != INDEX_NONE)
        {
            Sim->SetRenderOriginAnchor(Body, EndLocal - Sim->GetSimulation().GetBodyState(Body).Position);
        }
    }
    if (UTimeController* Time = UTimeController::Get(this))
    {
        Time->SetTimeScale(1.0);
        Time->Play();
    }
    UE_LOG(LogAstroInterstellar, Display, TEXT("Arrived at %s (%s)"), *Target.DisplayName, *ArrivalBody.ToString());
    OnArrived.Broadcast(ArrivalBody);
}

void UAstroInterstellarSubsystem::FinishNow()
{
    if (bFlying)
    {
        ScreenTime = Duration;
        State = Relativity::TripAt(Distance, Acceleration, TotalProper);
        if (!bInTarget)
        {
            EnterTargetSystem();
        }
        Apply();
        Arrive();
    }
}

void UAstroInterstellarSubsystem::Cancel()
{
    if (!bFlying)
    {
        return;
    }
    // There is nowhere to stop between the stars: finish at whichever system is loaded.
    if (bInTarget)
    {
        FinishNow();
        return;
    }
    bFlying = false;
    if (UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this))
    {
        Sim->SetObserverBeta(FAstroVector3d());
        Sim->SetRenderOrigin(StartLocal);
    }
    if (UTimeController* Time = UTimeController::Get(this))
    {
        Time->Play();
    }
}
