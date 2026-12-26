#pragma once
#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "AstroAudioSubsystem.generated.h"
// Everything you hear, all synthesised (Tools/Audio/build_audio.py): music for orbit and for
// interstellar flight, the rocket, the ship, countdown, staging, docking. It follows the mission and
// flight state; nothing else plays sound. There is no sound in space: as the air thins the roar fades
// to what the crew feel through the structure, and from the ground camera it arrives late, at the
// speed of sound. See CLAUDE.md "Sound".

class UAudioComponent;
class USoundWave;

UCLASS(Config = GameUserSettings)
class ASTROTRAVEL_API UAstroAudioSettings : public UObject
{
    GENERATED_BODY()

public:
    static UAstroAudioSettings* Get() { return GetMutableDefault<UAstroAudioSettings>(); }

    UPROPERTY(Config) float Effects = 0.8f; // 0..1
    UPROPERTY(Config) float Music = 0.6f;
    void Save() { SaveConfig(); }
};

UCLASS()
class ASTROTRAVEL_API UAstroAudioSubsystem : public UTickableWorldSubsystem
{
    GENERATED_BODY()

public:
    virtual bool ShouldCreateSubsystem(UObject* Outer) const override;
    virtual void OnWorldBeginPlay(UWorld& InWorld) override;
    virtual void Deinitialize() override;
    virtual void Tick(float DeltaTime) override;
    virtual TStatId GetStatId() const override;

private:
    enum ELoop { Orbit, Voyage, Roar, Hum, NumLoops };
    void Play(const TCHAR* Name, float Volume = 1.0f);
    static USoundWave* Load(const TCHAR* Name);

    UPROPERTY() TArray<TObjectPtr<UAudioComponent>> Loops;
    float Levels[NumLoops] = {};

    // Previous mission state, to notice changes.
    uint8 LastPhase = 255;
    int32 LastCount = MAX_int32;
    FString LastEvent;
    float RoarDelay = 0.0f;
    bool bWasFlying = false;
};
