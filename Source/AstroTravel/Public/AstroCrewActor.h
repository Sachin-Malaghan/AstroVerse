#pragma once
#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "Math/AstroVector3d.h"
#include "Subsystems/WorldSubsystem.h"
#include "AstroCrewActor.generated.h"

class USkeletalMeshComponent;
class UStaticMeshComponent;
class UAnimSequence;
class UAstroSimulationSubsystem;

UENUM()
enum class EAstroCrewAction : uint8 { Idle, Walk, Wave, Drift };

// One crew member in a pressure suit (missions, "Crew" in CLAUDE.md): a skinned suit with the person's
// head carried by its head bone. The assets are built per machine (Tools/Editor/build_crew.ps1).
UCLASS()
class ASTROTRAVEL_API AAstroCrewActor : public AActor
{
    GENERATED_BODY()

public:
    AAstroCrewActor();

    static constexpr int32 NumPeople = 4; // commander, pilot, engineer, scientist
    static bool AssetsPresent();
    static AAstroCrewActor* Spawn(UWorld* World, int32 Person, bool bEva);

    // Starts an action (blending from the previous one is not needed: cuts hide the changes).
    void Play(EAstroCrewAction Action, float Offset = 0.0f, float Rate = 1.0f);
    // Feet at FeetCm, facing Forward (engine space).
    void Place(const FVector& FeetCm, const FVector& Forward, const FVector& Up);
    // What the visor mirrors, and how bright the lamps are (White: the exposure's display white).
    void SetSurroundings(const FVector& Up, const FVector& ToSun, const FLinearColor& Ground, const FLinearColor& Sky, double White);

private:
    bool Build(int32 Person, bool bEva);

    UPROPERTY() TObjectPtr<USkeletalMeshComponent> Suit;
    UPROPERTY() TObjectPtr<UStaticMeshComponent> Head;
    UPROPERTY() TArray<TObjectPtr<class UMaterialInstanceDynamic>> Mirrors;
    UPROPERTY() TArray<TObjectPtr<class UMaterialInstanceDynamic>> Lamps;
    FString SuitName;
};

// The crew who join you when you walk on a world: launch suits on Earth, EVA suits elsewhere.
UCLASS()
class ASTROTRAVEL_API UAstroCrewSubsystem : public UTickableWorldSubsystem
{
    GENERATED_BODY()

public:
    virtual bool ShouldCreateSubsystem(UObject* Outer) const override;
    virtual void OnWorldBeginPlay(UWorld& InWorld) override; // loads the crew in the background
    virtual void Deinitialize() override;
    virtual void Tick(float DeltaTime) override;
    virtual TStatId GetStatId() const override;
    static UAstroCrewSubsystem* Get(const UObject* WorldContext);

    // Called by the pawn every frame it walks, once the render origin is final: the walker's position
    // and view direction in engine space. The crew stand in front of you and come along when you move on.
    void Accompany(const UAstroSimulationSubsystem* Sim, int32 Body, const FVector& WalkerCm, const FVector& ViewDir);

private:
    void Clear();
    TSharedPtr<struct FStreamableHandle> Preload; // keeps the crew's assets in memory
    TArray<TWeakObjectPtr<AAstroCrewActor>> Crew;
    // Sunlight thrown back by the ground: without it a suit's shaded side is black on an airless world.
    TWeakObjectPtr<class ADirectionalLight> Bounce;
    TArray<FAstroVector3d> Feet; // body-fixed
    FAstroVector3d Anchor;       // where they were placed (body-fixed)
    int32 OnBody = INDEX_NONE;
    int32 IdleFrames = 0;
};
