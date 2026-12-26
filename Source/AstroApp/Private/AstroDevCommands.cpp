// Developer commands for scripted validation runs (screenshots, camera aim). See CLAUDE.md Phase 4.
#include "HAL/IConsoleManager.h"
#include "Engine/GameViewportClient.h"
#include "Framework/Application/SlateApplication.h"
#include "Widgets/SViewport.h"
#include "AstroSimulationSubsystem.h"
#include "AstroPawnBase.h"
#include "AstroPlayerController.h"
#include "AstroUISubsystem.h"
#include "AstroHUDWidget.h"
#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
#include "Containers/Ticker.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"

namespace
{
    // The possessed pawn, or a level camera when nothing is possessed.
    AActor* ViewActor(UWorld* World)
    {
        APlayerController* PC = World ? World->GetFirstPlayerController() : nullptr;
        if (!PC)
        {
            return nullptr;
        }
        return PC->GetPawn() ? static_cast<AActor*>(PC->GetPawn()) : PC->GetViewTarget();
    }

    UCameraComponent* ViewCameraComponent(UWorld* World)
    {
        AActor* Actor = ViewActor(World);
        return Actor ? Actor->FindComponentByClass<UCameraComponent>() : nullptr;
    }

    // Places the view actor at the engine origin with a rotation, stopping any pawn motion.
    void PlaceView(AActor* Actor, const FRotator& Rotation)
    {
        Actor->SetActorLocationAndRotation(FVector::ZeroVector, Rotation);
        if (AAstroPawnBase* Pawn = Cast<AAstroPawnBase>(Actor))
        {
            Pawn->StopMotion();
            Pawn->StopOrbiting(); // an explicit camera placement wins over the orbit camera
        }
    }

    // A mouse click at game-window pixels, sent through the UI like a real one (the OS cursor stays put).
    FAutoConsoleCommandWithWorldAndArgs GAstroCmdClick(
        TEXT("astro.Debug.Click"), TEXT("astro.Debug.Click <x> <y>: click there (UI first, then the sky)"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            AAstroPlayerController* PC = World ? Cast<AAstroPlayerController>(World->GetFirstPlayerController()) : nullptr;
            UGameViewportClient* View = World ? World->GetGameViewport() : nullptr;
            const TSharedPtr<SWindow> Window = View ? View->GetWindow() : nullptr;
            const TSharedPtr<SViewport> Viewport = View ? View->GetGameViewportWidget() : nullptr;
            if (!PC || !Window || !Viewport || Args.Num() < 2)
            {
                return;
            }
            const FVector2D Pixel(FCString::Atof(*Args[0]), FCString::Atof(*Args[1]));
            const FVector2D At = FVector2D(Viewport->GetTickSpaceGeometry().GetAbsolutePosition()) + Pixel;
            FSlateApplication& Slate = FSlateApplication::Get();
            const FWidgetPath Path = Slate.LocateWindowUnderMouse(At, { Window.ToSharedRef() }, true);
            const bool bOnUI = Path.IsValid() && Path.GetLastWidget() != StaticCastSharedPtr<SWidget>(Viewport);
            UE_LOG(LogTemp, Display, TEXT("astro.Debug.Click %.0f %.0f -> %s"), Pixel.X, Pixel.Y, bOnUI ? *Path.GetLastWidget()->ToString() : TEXT("the sky"));
            if (!bOnUI)
            {
                PC->ClickAt(Pixel);
                return;
            }
            const TSet<FKey> None, Left = { EKeys::LeftMouseButton };
            const FModifierKeysState Keys;
            Slate.RoutePointerMoveEvent(Path, FPointerEvent(0, At, At - FVector2D(1, 0), None, EKeys::Invalid, 0, Keys), false);
            Slate.RoutePointerDownEvent(Path, FPointerEvent(0, At, At, Left, EKeys::LeftMouseButton, 0, Keys));
            Slate.RoutePointerUpEvent(Path, FPointerEvent(0, At, At, None, EKeys::LeftMouseButton, 0, Keys));
        }));

    // e.g. astro.Debug.DelayedExec 5 HighResShot 1920x1080 -- lets -ExecCmds script a timed run.
    FAutoConsoleCommandWithWorldAndArgs GAstroCmdDelayedExec(
        TEXT("astro.Debug.DelayedExec"), TEXT("astro.Debug.DelayedExec <seconds> <command...>"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            if (Args.Num() < 2)
            {
                return;
            }
            const float Delay = FCString::Atof(*Args[0]);
            FString Command;
            for (int32 i = 1; i < Args.Num(); ++i)
            {
                Command += (i > 1 ? TEXT(" ") : TEXT("")) + Args[i];
            }
            TWeakObjectPtr<UWorld> WeakWorld = World;
            FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateLambda([WeakWorld, Command](float)
            {
                // Through the player controller so viewport commands (HighResShot) are handled too.
                UWorld* TargetWorld = WeakWorld.Get();
                APlayerController* PC = TargetWorld ? TargetWorld->GetFirstPlayerController() : nullptr;
                if (PC)
                {
                    PC->ConsoleCommand(Command);
                }
                else if (GEngine)
                {
                    GEngine->Exec(TargetWorld, *Command);
                }
                return false;
            }), Delay);
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdCameraLookAt(
        TEXT("astro.Camera.LookAt"), TEXT("astro.Camera.LookAt <BodyID> - aim the view camera at a body"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(World);
            AActor* View = ViewActor(World);
            const int32 Body = Sim && Args.Num() > 0 ? Sim->FindBodyIndex(FName(*Args[0])) : INDEX_NONE;
            if (!View || Body == INDEX_NONE)
            {
                return;
            }
            const FVector Target = Sim->SimToScaledEnginePosition(Sim->GetSimulation().GetBodyState(Body).Position);
            View->SetActorRotation((Target - View->GetActorLocation()).Rotation());
        }));

    // Rodrigues rotation of V about unit Axis.
    FAstroVector3d Rotate(const FAstroVector3d& V, const FAstroVector3d& Axis, double Angle)
    {
        const double C = FMath::Cos(Angle), S = FMath::Sin(Angle);
        return V * C + Axis.Cross(V) * S + Axis * (Axis.Dot(V) * (1.0 - C));
    }

    // astro.Camera.Frame Saturn 6 40 20 -- camera 6 radii from Saturn, 40 deg phase angle
    // (Sun-body-camera), 20 deg above the ecliptic plane through the body; aimed at the body.
    FAutoConsoleCommandWithWorldAndArgs GAstroCmdCameraFrame(
        TEXT("astro.Camera.Frame"), TEXT("astro.Camera.Frame <BodyID> <distance_in_radii> [phase_deg=45] [elevation_deg=10]"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(World);
            AActor* View = ViewActor(World);
            const int32 Body = Sim && Args.Num() >= 2 ? Sim->FindBodyIndex(FName(*Args[0])) : INDEX_NONE;
            if (!View || Body == INDEX_NONE)
            {
                return;
            }
            const double Radii = FCString::Atod(*Args[1]);
            const double Phase = FMath::DegreesToRadians(Args.Num() > 2 ? FCString::Atod(*Args[2]) : 45.0);
            const double Elevation = FMath::DegreesToRadians(Args.Num() > 3 ? FCString::Atod(*Args[3]) : 10.0);

            const FBodyRegistry& Registry = Sim->GetRegistry();
            const FAstroVector3d BodyPos = Sim->GetSimulation().GetBodyState(Body).Position;
            FAstroVector3d ToSun = (Sim->GetSimulation().GetBodyState(Registry.GetStarIndex()).Position - BodyPos).Normalized();
            const FAstroVector3d Up(0.0, 0.0, 1.0);
            if (ToSun.Length() < 0.5)
            {
                ToSun = FAstroVector3d(1.0, 0.0, 0.0); // framing the star itself
            }
            FAstroVector3d Dir = Rotate(ToSun, Up, Phase);
            const FAstroVector3d Side = Dir.Cross(Up).Normalized();
            Dir = Rotate(Dir, Side, -Elevation).Normalized();

            const double Distance = Radii * Registry.Get(Body).EquatorialRadiusMeters;
            Sim->SetRenderOriginAnchor(Body, Dir * Distance);
            // Aim along the true direction (direction is preserved by scaled space).
            PlaceView(View, Sim->SimToEngineDirection(-Dir).Rotation());
        }));

    // Engine axes in a landed frame: +X east, -Y north, +Z up. Yaw 0 = east, -90 = north.
    FAutoConsoleCommandWithWorldAndArgs GAstroCmdCameraLook(
        TEXT("astro.Camera.Look"), TEXT("astro.Camera.Look <yaw_deg> <pitch_deg> - aim the view camera in engine axes"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            AActor* View = ViewActor(World);
            if (View && Args.Num() >= 2)
            {
                PlaceView(View, FRotator(FCString::Atod(*Args[1]), FCString::Atod(*Args[0]), 0.0));
            }
        }));

    // astro.Origin.LandSun Moon 8 2 -- stand where the Sun is 8 deg above the horizon, 2 m up,
    // facing across the light so relief and shadows read well.
    FAutoConsoleCommandWithWorldAndArgs GAstroCmdOriginLandSun(
        TEXT("astro.Origin.LandSun"), TEXT("astro.Origin.LandSun <BodyID> <sun_elevation_deg> [altitude_m=2] [view_pitch_deg=-8]"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(World);
            AActor* View = ViewActor(World);
            const int32 Body = Sim && Args.Num() >= 2 ? Sim->FindBodyIndex(FName(*Args[0])) : INDEX_NONE;
            if (!View || Body == INDEX_NONE)
            {
                return;
            }
            const double Elevation = FMath::DegreesToRadians(FCString::Atod(*Args[1]));
            const double Altitude = Args.Num() > 2 ? FCString::Atod(*Args[2]) : 2.0;
            const double Pitch = Args.Num() > 3 ? FCString::Atod(*Args[3]) : -8.0;
            const FBodyDefinition& Def = Sim->GetRegistry().Get(Body);
            const FAstroMatrix3d SimToBody = Def.GetOrientationAt(Sim->GetSimulation().GetSimSeconds()).Transposed();
            const FAstroVector3d SunBF = (SimToBody * (Sim->GetSimulation().GetBodyState(Sim->GetRegistry().GetStarIndex()).Position
                                                      - Sim->GetSimulation().GetBodyState(Body).Position)).Normalized();
            // Walk from the subsolar point toward a pole by (90 - elevation) degrees.
            FAstroVector3d Axis = SunBF.Cross(FAstroVector3d(0, 0, 1)).Normalized();
            if (Axis.LengthSquared() < 0.5)
            {
                Axis = FAstroVector3d(1, 0, 0);
            }
            const double Angle = UE_HALF_PI - Elevation;
            const FAstroVector3d Dir = (SunBF * FMath::Cos(Angle) + Axis.Cross(SunBF) * FMath::Sin(Angle)).Normalized();
            const double Ground = Def.Terrain.IsValid() ? Def.Terrain->EllipsoidRadius(Dir) + Def.Terrain->HeightAt(Dir, 0.5) : Def.EquatorialRadiusMeters;
            Sim->SetRenderOriginBodyFixed(Body, Dir * (Ground + Altitude));
            // Face 90 deg from the Sun's azimuth: side light.
            const FVector SunEngine = Sim->SimToEngineDirection(Def.GetOrientationAt(Sim->GetSimulation().GetSimSeconds()) * SunBF);
            const double SunYaw = FMath::RadiansToDegrees(FMath::Atan2(SunEngine.Y, SunEngine.X));
            PlaceView(View, FRotator(Pitch, SunYaw + 90.0, 0.0));
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdPawnStatus(
        TEXT("astro.Pawn.Status"), TEXT("Print the pawn's locomotion, reference body, frame, altitude and speed"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>&, UWorld* World)
        {
            const AAstroPawnBase* Pawn = Cast<AAstroPawnBase>(ViewActor(World));
            const UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(World);
            if (Pawn && Sim)
            {
                UE_LOG(LogTemp, Display, TEXT("Pawn: %s near %s, %s frame, altitude %.2f m, speed %.2f m/s%s%s"),
                    Pawn->GetLocomotion() == EAstroLocomotion::Walking ? TEXT("walking") : TEXT("flying"),
                    *Pawn->GetReferenceBody().ToString(), Sim->IsRotatingFrame() ? TEXT("co-rotating") : TEXT("inertial"),
                    Pawn->GetAltitude(), Pawn->GetSpeedMetersPerSecond(), Pawn->IsOrbiting() ? TEXT(", orbiting ") : TEXT(""),
                    Pawn->IsOrbiting() ? *Pawn->GetOrbitBody().ToString() : TEXT(""));
            }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdPawnLand(
        TEXT("astro.Pawn.Land"), TEXT("Land the pawn (walk) if low over a solid surface, or take off"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>&, UWorld* World)
        {
            if (AAstroPawnBase* Pawn = Cast<AAstroPawnBase>(ViewActor(World)))
            {
                Pawn->ToggleLanding();
            }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdCameraLookDown(
        TEXT("astro.Camera.LookDown"), TEXT("Aim the view camera straight down the ecliptic pole"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>&, UWorld* World)
        {
            if (AActor* View = ViewActor(World))
            {
                PlaceView(View, FRotator(-90.0, 0.0, 0.0));
            }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdCameraFOV(
        TEXT("astro.Camera.FOV"), TEXT("astro.Camera.FOV <degrees>"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            UCameraComponent* Camera = ViewCameraComponent(World);
            if (Camera && Args.Num() > 0)
            {
                Camera->SetFieldOfView(FCString::Atof(*Args[0]));
                if (AAstroPawnBase* Pawn = Cast<AAstroPawnBase>(ViewActor(World))) { Pawn->SetTelescopeFOV(FCString::Atof(*Args[0])); }
            }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdSelect(
        TEXT("astro.Select"), TEXT("astro.Select <BodyID> - select a body as if clicked (HUD info card)"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            AAstroPlayerController* PC = World ? Cast<AAstroPlayerController>(World->GetFirstPlayerController()) : nullptr;
            if (PC && Args.Num() > 0)
            {
                PC->SelectBody(FName(*Args[0]));
            }
        }));

    // astro.Site 28.6139 77.2090 5.5 New Delhi  |  astro.Site.On Mars 18.65 226.2 0 Olympus Mons
    void RunSite(UWorld* World, FName Body, const TArray<FString>& Args, int32 First)
    {
        AAstroPlayerController* PC = World ? Cast<AAstroPlayerController>(World->GetFirstPlayerController()) : nullptr;
        if (!PC || Args.Num() < First + 2)
        {
            return;
        }
        const double Zone = Args.Num() > First + 2 ? FCString::Atod(*Args[First + 2]) : 0.0;
        FString Name;
        for (int32 i = First + 3; i < Args.Num(); ++i)
        {
            Name += (Name.IsEmpty() ? TEXT("") : TEXT(" ")) + Args[i];
        }
        PC->GoToSite(Body, FCString::Atod(*Args[First]), FCString::Atod(*Args[First + 1]), Zone, Name);
    }

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdSite(
        TEXT("astro.Site"), TEXT("astro.Site <lat_deg> <east_lon_deg> [utc_offset_h] [name...] - stand at a place on Earth with its sun data"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World) { RunSite(World, TEXT("Earth"), Args, 0); }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdSiteOn(
        TEXT("astro.Site.On"), TEXT("astro.Site.On <BodyID> <lat_deg> <east_lon_deg> [utc_offset_h] [name...]"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            if (Args.Num() > 0) { RunSite(World, FName(*Args[0]), Args, 1); }
        }));

    FAutoConsoleCommandWithWorld GAstroCmdSiteClear(
        TEXT("astro.Site.Clear"), TEXT("Remove the site overlay"),
        FConsoleCommandWithWorldDelegate::CreateLambda([](UWorld* World)
        {
            if (AAstroPlayerController* PC = World ? Cast<AAstroPlayerController>(World->GetFirstPlayerController()) : nullptr) { PC->ClearSite(); }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdHome(
        TEXT("astro.Home"), TEXT("Return to the home view (Earth)"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>&, UWorld* World)
        {
            if (AAstroPawnBase* Pawn = World && World->GetFirstPlayerController() ? Cast<AAstroPawnBase>(World->GetFirstPlayerController()->GetPawn()) : nullptr) { Pawn->GoHome(); }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdFocus(
        TEXT("astro.Focus"), TEXT("astro.Focus <BodyID> [distance_radii] - orbit a body (wheel zooms)"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            AAstroPawnBase* Pawn = World && World->GetFirstPlayerController() ? Cast<AAstroPawnBase>(World->GetFirstPlayerController()->GetPawn()) : nullptr;
            if (Pawn && Args.Num() > 0) { Pawn->FocusOn(FName(*Args[0]), Args.Num() > 1 ? FCString::Atod(*Args[1]) : 0.0, false); }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdFace(
        TEXT("astro.Face"), TEXT("astro.Face <BodyID> - turn smoothly to look at a body (U = the Sun)"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            AAstroPawnBase* Pawn = World && World->GetFirstPlayerController() ? Cast<AAstroPawnBase>(World->GetFirstPlayerController()->GetPawn()) : nullptr;
            if (Pawn && Args.Num() > 0) { Pawn->FaceBody(FName(*Args[0])); }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdPickAt(
        TEXT("astro.Debug.PickAt"), TEXT("astro.Debug.PickAt <x_px> <y_px> - select the body under a screen point, as a mouse click would"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            AAstroPlayerController* PC = World ? Cast<AAstroPlayerController>(World->GetFirstPlayerController()) : nullptr;
            if (PC && Args.Num() >= 2)
            {
                const FName Body = PC->FindBodyAtScreen(FVector2D(FCString::Atof(*Args[0]), FCString::Atof(*Args[1])));
                UE_LOG(LogTemp, Display, TEXT("PickAt %s,%s -> %s"), *Args[0], *Args[1], *Body.ToString());
                PC->SelectBody(Body);
            }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdZoom(
        TEXT("astro.Debug.Zoom"), TEXT("astro.Debug.Zoom <notches> - as the mouse wheel (positive = closer)"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            AAstroPawnBase* Pawn = World && World->GetFirstPlayerController() ? Cast<AAstroPawnBase>(World->GetFirstPlayerController()->GetPawn()) : nullptr;
            if (Pawn && Args.Num() > 0) { Pawn->AddZoomSteps(FCString::Atof(*Args[0])); }
        }));

    FAutoConsoleCommandWithWorld GAstroCmdStargaze(
        TEXT("astro.Stargaze"), TEXT("Stand on Mauna Kea at 21:30 tonight with the constellations on"),
        FConsoleCommandWithWorldDelegate::CreateLambda([](UWorld* World)
        {
            if (AAstroPlayerController* PC = World ? Cast<AAstroPlayerController>(World->GetFirstPlayerController()) : nullptr) { PC->Stargaze(); }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdStarFace(
        TEXT("astro.Star.Face"), TEXT("astro.Star.Face <name> [fov] - select a star and turn to it, optionally through the telescope"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            AAstroPlayerController* PC = World ? Cast<AAstroPlayerController>(World->GetFirstPlayerController()) : nullptr;
            AAstroPawnBase* Pawn = PC ? Cast<AAstroPawnBase>(PC->GetPawn()) : nullptr;
            const UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(World);
            FAstroStarSystemInfo Star;
            if (Pawn && Sim && Args.Num() > 0 && FAstroStarSystems::Resolve(FName(*Args[0]), Star))
            {
                PC->SelectBody(Star.SystemID);
                Pawn->FaceDirection((Star.PositionPc - Sim->GetObserverPc()).Normalized());
                if (Args.Num() > 1) { Pawn->SetTelescopeFOV(FCString::Atof(*Args[1])); }
            }
        }));

    FAutoConsoleCommandWithWorldAndArgs GAstroCmdUIToggle(
        TEXT("astro.UI.Toggle"), TEXT("astro.UI.Toggle HUD|Help|Menu|Mission"),
        FConsoleCommandWithWorldAndArgsDelegate::CreateLambda([](const TArray<FString>& Args, UWorld* World)
        {
            UAstroUISubsystem* UI = World ? UAstroUISubsystem::Get(World->GetFirstPlayerController()) : nullptr;
            if (!UI || Args.Num() == 0)
            {
                return;
            }
            if (Args[0] == TEXT("Help")) { UI->ToggleHelp(); }
            else if (Args[0] == TEXT("Menu")) { UI->ToggleMenu(); }
            else if (Args[0] == TEXT("Mission")) { if (UI->GetHUD()) { UI->GetHUD()->ToggleMissionPanel(); } }
            else { UI->ToggleHUD(); }
        }));
}
