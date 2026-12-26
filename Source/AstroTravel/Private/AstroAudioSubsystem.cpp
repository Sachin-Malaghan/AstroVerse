// See CLAUDE.md "Sound".
#include "AstroAudioSubsystem.h"
#include "AstroInterstellarSubsystem.h"
#include "AstroMissionSubsystem.h"
#include "AstroTravelSubsystem.h"
#include "Components/AudioComponent.h"
#include "Engine/World.h"
#include "Kismet/GameplayStatics.h"
#include "Sound/SoundWave.h"

namespace
{
    const TCHAR* const LoopNames[] = { TEXT("OrbitMusic_Loop"), TEXT("VoyageMusic_Loop"), TEXT("RocketRoar_Loop"), TEXT("ShipHum_Loop") };
}

bool UAstroAudioSubsystem::ShouldCreateSubsystem(UObject* Outer) const
{
    const UWorld* World = Cast<UWorld>(Outer);
    return World && (World->WorldType == EWorldType::Game || World->WorldType == EWorldType::PIE);
}

TStatId UAstroAudioSubsystem::GetStatId() const
{
    RETURN_QUICK_DECLARE_CYCLE_STAT(UAstroAudioSubsystem, STATGROUP_Tickables);
}

USoundWave* UAstroAudioSubsystem::Load(const TCHAR* Name)
{
    return LoadObject<USoundWave>(nullptr, *FString::Printf(TEXT("/Game/Audio/%s.%s"), Name, Name));
}

void UAstroAudioSubsystem::OnWorldBeginPlay(UWorld& InWorld)
{
    Super::OnWorldBeginPlay(InWorld);
    for (int32 i = 0; i < NumLoops; ++i)
    {
        UAudioComponent* C = nullptr;
        if (USoundWave* Sound = Load(LoopNames[i]))
        {
            // Silent loops keep running so they fade in anywhere without a restart.
            C = UGameplayStatics::CreateSound2D(&InWorld, Sound, 1.0f, 1.0f, 0.0f, nullptr, true, false);
            if (C)
            {
                C->bIsUISound = true; // keeps playing under the pause menu
                C->SetVolumeMultiplier(0.0001f);
                C->Play();
            }
        }
        Loops.Add(C);
    }
}

void UAstroAudioSubsystem::Deinitialize()
{
    for (UAudioComponent* C : Loops)
    {
        if (C) { C->Stop(); }
    }
    Loops.Reset();
    Super::Deinitialize();
}

void UAstroAudioSubsystem::Play(const TCHAR* Name, float Volume)
{
    const float V = Volume * UAstroAudioSettings::Get()->Effects;
    if (USoundWave* Sound = V > 0.0f ? Load(Name) : nullptr)
    {
        UGameplayStatics::PlaySound2D(GetWorld(), Sound, V);
    }
}

void UAstroAudioSubsystem::Tick(float DeltaTime)
{
    Super::Tick(DeltaTime);
    const UAstroAudioSettings* Settings = UAstroAudioSettings::Get();
    const UAstroMissionSubsystem* Mission = UAstroMissionSubsystem::Get(this);
    const UAstroInterstellarSubsystem* Flight = UAstroInterstellarSubsystem::Get(this);
    const UAstroTravelSubsystem* Travel = UAstroTravelSubsystem::Get(this);

    float Target[NumLoops] = { 0.55f, 0.0f, 0.0f, 0.0f };
    const bool bFlying = Flight && Flight->IsFlying();
    if (Mission && Mission->GetStatus().bActive)
    {
        const FAstroMissionStatus& S = Mission->GetStatus();
        const uint8 Phase = static_cast<uint8>(S.Phase);
        if (S.Phase == EAstroMissionPhase::Countdown)
        {
            Target[Orbit] = 0.0f;
            const int32 Count = FMath::CeilToInt32(-S.MissionSeconds);
            if (Count != LastCount && Count > 0 && Count <= 10) { Play(TEXT("CountBeep"), 0.6f); }
            LastCount = Count;
            RoarDelay = 0.0f;
            Target[Hum] = 0.12f;
        }
        const bool bIgnited = (S.Phase == EAstroMissionPhase::Countdown && S.MissionSeconds > -3.0) || S.Phase == EAstroMissionPhase::Ascent;
        if (bIgnited)
        {
            // Half a kilometre from the pad: a second and a half late.
            RoarDelay += DeltaTime;
            const float Air = static_cast<float>(FMath::Exp(-S.AltitudeKm / 14.0));
            Target[Orbit] = 0.0f;
            Target[Roar] = RoarDelay < 1.4f ? 0.0f : FMath::Clamp((RoarDelay - 1.4f) / 2.0f, 0.0f, 1.0f) * (0.95f * Air + 0.05f);
            Target[Hum] = 0.15f + 0.45f * (1.0f - Air);
        }
        if (Phase != LastPhase)
        {
            if (S.Phase == EAstroMissionPhase::Ascent) { Play(TEXT("CountZero"), 0.6f); }
            if (S.Phase == EAstroMissionPhase::Docked) { Play(TEXT("Docking")); }
            if (S.Phase == EAstroMissionPhase::Parked && LastPhase != 255) { Play(TEXT("Arrival"), 0.8f); }
            LastPhase = Phase;
        }
        if (S.EventText != LastEvent)
        {
            LastEvent = S.EventText;
            const bool bBang = S.Phase == EAstroMissionPhase::Ascent || S.Phase == EAstroMissionPhase::Coast;
            if (bBang && (LastEvent.Contains(TEXT("separation")) || LastEvent.Contains(TEXT("jettison"))))
            {
                Play(TEXT("Staging"), 0.8f);
            }
            else if (S.Phase != EAstroMissionPhase::Countdown && !bFlying)
            {
                Play(TEXT("RadioTone"), 0.5f);
            }
        }
        if (S.Phase == EAstroMissionPhase::Coast || S.Phase == EAstroMissionPhase::Rendezvous || S.Phase == EAstroMissionPhase::Docked)
        {
            Target[Hum] = 0.18f;
        }
    }
    else
    {
        LastPhase = 255;
        LastEvent.Reset();
    }
    if (bFlying)
    {
        Target[Orbit] = 0.0f;
        Target[Voyage] = 0.75f;
        Target[Hum] = 0.10f + 0.42f * static_cast<float>(Flight->GetEnginePower());
        Target[Roar] = 0.0f;
    }
    else if (Travel && Travel->IsTravelling())
    {
        Target[Hum] = 0.15f + 0.4f * static_cast<float>(Travel->GetWarpIntensity());
    }

    for (int32 i = 0; i < Loops.Num(); ++i)
    {
        // Music breathes in and out over seconds; engines follow the throttle.
        const float Rate = i == Orbit || i == Voyage ? 0.55f : 3.0f;
        Levels[i] = FMath::Lerp(Levels[i], Target[i], 1.0f - FMath::Exp(-Rate * DeltaTime));
        if (Loops[i])
        {
            const float Bus = i == Orbit || i == Voyage ? Settings->Music : Settings->Effects;
            Loops[i]->SetVolumeMultiplier(FMath::Max(Levels[i] * Bus, 0.0001f));
        }
    }
}
