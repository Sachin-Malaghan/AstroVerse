// See CLAUDE.md "Crew".
#include "AstroCrewActor.h"
#include "Animation/AnimSequence.h"
#include "AstroSimulationSubsystem.h"
#include "BodyTerrain.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/DirectionalLight.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/AssetManager.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/StreamableManager.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "HAL/IConsoleManager.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Math/AstroConstants.h"
#include "Misc/PackageName.h"

static TAutoConsoleVariable<int32> CVarAstroCrew(
    TEXT("astro.UI.Crew"), 1, TEXT("Show the crew: beside you on a surface, at the pad before launch, and outside the ship."));

namespace
{
    const TCHAR* People[AAstroCrewActor::NumPeople] = { TEXT("Commander"), TEXT("Pilot"), TEXT("Engineer"), TEXT("Scientist") };
    // Stripe colour and height of each crew member.
    const FLinearColor Accents[AAstroCrewActor::NumPeople] = { FLinearColor(0.80f, 0.20f, 0.025f), FLinearColor(0.02f, 0.16f, 0.55f), FLinearColor(0.62f, 0.42f, 0.02f), FLinearColor(0.03f, 0.35f, 0.20f) };
    const float Heights[AAstroCrewActor::NumPeople] = { 0.97f, 1.035f, 1.02f, 0.95f };
    constexpr double SoleCm = 2.4; // the soles hang this far below the mesh origin
}

AAstroCrewActor::AAstroCrewActor()
{
    PrimaryActorTick.bCanEverTick = false;
    Suit = CreateDefaultSubobject<USkeletalMeshComponent>(TEXT("Suit"));
    SetRootComponent(CreateDefaultSubobject<USceneComponent>(TEXT("Root")));
    Suit->SetupAttachment(RootComponent);
    Suit->SetRelativeRotation(FRotator(0, -90, 0)); // the glTF front is +Y
    Head = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Head"));
    Head->SetupAttachment(Suit);
    for (UPrimitiveComponent* C : TArray<UPrimitiveComponent*>{ Suit, Head })
    {
        C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
        C->bNeverDistanceCull = true;
        C->SetCastShadow(true);
    }
    Suit->SetAnimationMode(EAnimationMode::AnimationSingleNode);
}

bool AAstroCrewActor::AssetsPresent()
{
    return CVarAstroCrew.GetValueOnGameThread() != 0
        && FPackageName::DoesPackageExist(TEXT("/Game/Crew/Suit_Eva/SK_Suit_Eva"))
        && FPackageName::DoesPackageExist(TEXT("/Game/Crew/Suit_Launch/SK_Suit_Launch"));
}

AAstroCrewActor* AAstroCrewActor::Spawn(UWorld* World, int32 Person, bool bEva)
{
    FActorSpawnParameters Params;
    Params.ObjectFlags |= RF_Transient;
    AAstroCrewActor* A = World->SpawnActor<AAstroCrewActor>(Params);
    if (A && !A->Build(FMath::Clamp(Person, 0, NumPeople - 1), bEva))
    {
        A->Destroy();
        return nullptr;
    }
    return A;
}

bool AAstroCrewActor::Build(int32 Person, bool bEva)
{
    SuitName = bEva ? TEXT("Eva") : TEXT("Launch");
    USkeletalMesh* Mesh = LoadObject<USkeletalMesh>(nullptr, *FString::Printf(TEXT("/Game/Crew/Suit_%s/SK_Suit_%s"), *SuitName, *SuitName));
    if (!Mesh)
    {
        return false;
    }
    Suit->SetSkeletalMesh(Mesh);
    Suit->SetBoundsScale(1.5f); // raised arms, floating legs
    SetActorScale3D(FVector(Heights[Person]));

    // The head was modelled in place on the standing body: undo the head bone's reference pose.
    const FReferenceSkeleton& Ref = Mesh->GetRefSkeleton();
    FTransform Bone;
    for (int32 i = Ref.FindBoneIndex(TEXT("head")); i != INDEX_NONE; i = Ref.GetParentIndex(i))
    {
        Bone = Bone * Ref.GetRefBonePose()[i];
    }
    if (UStaticMesh* HeadMesh = LoadObject<UStaticMesh>(nullptr, *FString::Printf(TEXT("/Game/Crew/%s/SM_Head_%s"), People[Person], People[Person])))
    {
        Head->SetStaticMesh(HeadMesh);
        Head->AttachToComponent(Suit, FAttachmentTransformRules::KeepRelativeTransform, TEXT("head"));
        Head->SetRelativeTransform(Bone.Inverse());
        if (bEva)
        {
            Head->SetForcedLodModel(FMath::Min(3, HeadMesh->GetNumLODs())); // barely seen behind the gold visor
        }
    }

    const TArray<FName> Slots = Suit->GetMaterialSlotNames();
    for (const FName Slot : Slots)
    {
        const int32 i = Suit->GetMaterialIndex(Slot);
        const bool bMirror = Slot == TEXT("Glass") || Slot == TEXT("Visor");
        if (!bMirror && Slot != TEXT("FabricAccent") && Slot != TEXT("Window"))
        {
            continue;
        }
        UMaterialInstanceDynamic* MID = Suit->CreateDynamicMaterialInstance(i);
        if (Slot == TEXT("FabricAccent"))
        {
            MID->SetVectorParameterValue(TEXT("Tint"), Accents[Person]);
        }
        else
        {
            (bMirror ? Mirrors : Lamps).Add(MID);
        }
    }
    Play(EAstroCrewAction::Idle);
    return true;
}

void AAstroCrewActor::Play(EAstroCrewAction Action, float Offset, float Rate)
{
    static const TCHAR* Names[] = { TEXT("Idle"), TEXT("Walk"), TEXT("Wave"), TEXT("Drift") };
    const TCHAR* Name = Names[static_cast<int32>(Action)];
    if (UAnimSequence* Anim = LoadObject<UAnimSequence>(nullptr, *FString::Printf(TEXT("/Game/Crew/Suit_%s/A_%s_%s"), *SuitName, *SuitName, Name)))
    {
        Suit->PlayAnimation(Anim, true);
        Suit->SetPosition(FMath::Fmod(Offset, FMath::Max(Anim->GetPlayLength(), 0.01f)), false);
        Suit->SetPlayRate(Rate);
    }
}

void AAstroCrewActor::Place(const FVector& FeetCm, const FVector& Forward, const FVector& Up)
{
    SetActorLocationAndRotation(FeetCm + Up * (SoleCm * GetActorScale3D().Z), FRotationMatrix::MakeFromZX(Up, Forward).ToQuat());
}

void AAstroCrewActor::SetSurroundings(const FVector& Up, const FVector& ToSun, const FLinearColor& Ground, const FLinearColor& Sky, double White)
{
    for (UMaterialInstanceDynamic* M : Mirrors)
    {
        M->SetVectorParameterValue(TEXT("Up"), FLinearColor(Up));
        M->SetVectorParameterValue(TEXT("Sun"), FLinearColor(ToSun));
        M->SetScalarParameterValue(TEXT("SunGlint"), static_cast<float>(White));
        M->SetVectorParameterValue(TEXT("Ground"), Ground * static_cast<float>(White));
        M->SetVectorParameterValue(TEXT("Sky"), Sky * static_cast<float>(White));
    }
    for (UMaterialInstanceDynamic* M : Lamps)
    {
        M->SetVectorParameterValue(TEXT("Glow"), FLinearColor(1.0f, 0.95f, 0.85f) * static_cast<float>(White * 0.9));
    }
}

// ------------------------------------------------------------------ companions on a surface

UAstroCrewSubsystem* UAstroCrewSubsystem::Get(const UObject* WorldContext)
{
    const UWorld* World = WorldContext ? WorldContext->GetWorld() : nullptr;
    return World ? World->GetSubsystem<UAstroCrewSubsystem>() : nullptr;
}

bool UAstroCrewSubsystem::ShouldCreateSubsystem(UObject* Outer) const
{
    const UWorld* World = Cast<UWorld>(Outer);
    return Super::ShouldCreateSubsystem(Outer) && World && World->IsGameWorld();
}

void UAstroCrewSubsystem::OnWorldBeginPlay(UWorld& InWorld)
{
    Super::OnWorldBeginPlay(InWorld);
    if (!AAstroCrewActor::AssetsPresent())
    {
        return;
    }
    TArray<FSoftObjectPath> Paths;
    for (const TCHAR* S : { TEXT("Launch"), TEXT("Eva") })
    {
        Paths.Emplace(FString::Printf(TEXT("/Game/Crew/Suit_%s/SK_Suit_%s.SK_Suit_%s"), S, S, S));
        for (const TCHAR* A : { TEXT("Idle"), TEXT("Walk"), TEXT("Wave"), TEXT("Drift") })
        {
            Paths.Emplace(FString::Printf(TEXT("/Game/Crew/Suit_%s/A_%s_%s.A_%s_%s"), S, S, A, S, A));
        }
    }
    for (const TCHAR* P : People)
    {
        Paths.Emplace(FString::Printf(TEXT("/Game/Crew/%s/SM_Head_%s.SM_Head_%s"), P, P, P));
    }
    Preload = UAssetManager::GetStreamableManager().RequestAsyncLoad(Paths);
}

void UAstroCrewSubsystem::Deinitialize()
{
    if (Preload.IsValid())
    {
        Preload->ReleaseHandle();
        Preload.Reset();
    }
    Super::Deinitialize();
}

TStatId UAstroCrewSubsystem::GetStatId() const
{
    RETURN_QUICK_DECLARE_CYCLE_STAT(UAstroCrewSubsystem, STATGROUP_Tickables);
}

void UAstroCrewSubsystem::Clear()
{
    for (const TWeakObjectPtr<AAstroCrewActor>& C : Crew)
    {
        if (C.IsValid()) { C->Destroy(); }
    }
    if (Bounce.IsValid()) { Bounce->Destroy(); }
    Bounce.Reset();
    Crew.Reset();
    Feet.Reset();
    OnBody = INDEX_NONE;
}

void UAstroCrewSubsystem::Tick(float DeltaTime)
{
    if (Crew.Num() > 0 && ++IdleFrames > 3) // nobody is walking any more
    {
        Clear();
    }
}

void UAstroCrewSubsystem::Accompany(const UAstroSimulationSubsystem* Sim, int32 Body, const FVector& WalkerCm, const FVector& ViewDir)
{
    IdleFrames = 0;
    const FBodyDefinition& Def = Sim->GetRegistry().Get(Body);
    if (!Def.Terrain.IsValid() || !AAstroCrewActor::AssetsPresent())
    {
        Clear();
        return;
    }
    const FAstroMatrix3d Orientation = Def.GetOrientationAt(Sim->GetSimulation().GetSimSeconds());
    const FAstroVector3d Centre = Sim->GetSimulation().GetBodyState(Body).Position;
    const FAstroVector3d WalkerBF = Orientation.Transposed() * (Sim->EngineToSimPosition(WalkerCm) - Centre);
    const FAstroVector3d UpBF = WalkerBF.Normalized();
    if (OnBody != Body || Crew.Num() == 0 || (WalkerBF - Anchor).Length() > 45.0)
    {
        if (OnBody != Body)
        {
            Clear();
        }
        FAstroVector3d Ahead = Orientation.Transposed() * Sim->EngineToSimDirection(ViewDir);
        Ahead = Ahead - UpBF * Ahead.Dot(UpBF);
        if (Ahead.Length() < 1e-3)
        {
            return;
        }
        Ahead = Ahead.Normalized();
        const FVector UpEngine = Sim->SimToEngineDirection(Orientation * UpBF);
        const FVector AheadEngine = Sim->SimToEngineDirection(Orientation * Ahead);
        const FAstroVector3d Right = Orientation.Transposed() * Sim->EngineToSimDirection(FVector::CrossProduct(UpEngine, AheadEngine));
        // A loose arc in front of you: (ahead, right) metres.
        const FVector2D Spots[AAstroCrewActor::NumPeople] = { FVector2D(4.6, -0.7), FVector2D(5.3, 0.75), FVector2D(5.0, -2.5), FVector2D(6.3, 2.5) };
        const bool bEarth = Def.BodyID == TEXT("Earth");
        Feet.SetNum(AAstroCrewActor::NumPeople);
        for (int32 i = 0; i < AAstroCrewActor::NumPeople; ++i)
        {
            Feet[i] = Def.Terrain->SurfacePoint((WalkerBF + Ahead * Spots[i].X + Right * Spots[i].Y).Normalized(), 0.5);
            if (!Crew.IsValidIndex(i))
            {
                AAstroCrewActor* A = AAstroCrewActor::Spawn(GetWorld(), i, !bEarth);
                if (!A)
                {
                    Clear();
                    return;
                }
                A->Play(i == 1 ? EAstroCrewAction::Wave : EAstroCrewAction::Idle, 1.7f * i, 0.92f + 0.05f * i);
                Crew.Add(A);
            }
        }
        Anchor = WalkerBF;
        OnBody = Body;
    }
    const FBodyDefinition& Star = Sim->GetRegistry().Get(Sim->GetRegistry().GetStarIndex());
    const FAstroVector3d ToSun = Sim->GetSimulation().GetBodyState(Sim->GetRegistry().GetStarIndex()).Position - Centre;
    const double Lux = Star.LuminosityWatts / (4.0 * AstroConstants::Pi * ToSun.Dot(ToSun)) * 93.0;
    const double White = 1.2 * FMath::Pow(2.0, FMath::Min(FMath::Log2(FMath::Max(Lux, 5.0) / 2.5), 23.5)); // as the space environment meters
    const FVector SunDir = Sim->SimToEngineDirection(ToSun.Normalized());
    const FVector WalkerUp = Sim->SimToEngineDirection(Orientation * UpBF).GetSafeNormal();
    if (!Bounce.IsValid())
    {
        Bounce = GetWorld()->SpawnActor<ADirectionalLight>();
        if (Bounce.IsValid())
        {
            Bounce->SetMobility(EComponentMobility::Movable);
            UDirectionalLightComponent* L = Bounce->GetComponent();
            L->SetAtmosphereSunLight(false);
            L->SetCastShadows(false);
            L->SetForwardShadingPriority(0); // below the Sun
        }
    }
    if (Bounce.IsValid())
    {
        // Albedo 0.16 over the half of the world below; tilted, as the brightest ground lies away from the Sun.
        const double Elevation = FMath::Max(FVector::DotProduct(WalkerUp, SunDir), 0.0);
        const FVector Travel = (WalkerUp - (SunDir - WalkerUp * FVector::DotProduct(SunDir, WalkerUp)) * -0.6).GetSafeNormal();
        Bounce->SetActorRotation(Travel.Rotation());
        Bounce->GetComponent()->SetIntensity(static_cast<float>(Lux * 0.16 * FMath::Min(Elevation * 1.6, 1.0)));
        Bounce->GetComponent()->SetLightColor(Def.BodyID == TEXT("Mars") ? FLinearColor(1.0f, 0.68f, 0.45f) : FLinearColor(1.0f, 0.97f, 0.92f));
    }
    for (int32 i = 0; i < Crew.Num(); ++i)
    {
        if (!Crew[i].IsValid())
        {
            Clear();
            return;
        }
        const FVector Up = Sim->SimToEngineDirection(Orientation * Feet[i].Normalized()).GetSafeNormal();
        const FVector At = Sim->SimToEnginePosition(Centre + Orientation * Feet[i]);
        const FVector Toward = Sim->SimToEnginePosition(Centre + Orientation * Anchor) - At;
        const float Day = static_cast<float>(FMath::SmoothStep(-0.02, 0.25, FVector::DotProduct(Up, SunDir)));
        const bool bEarth = Def.BodyID == TEXT("Earth");
        const FLinearColor Ground = bEarth ? FLinearColor(0.20f, 0.18f, 0.14f) : Def.BodyID == TEXT("Mars") ? FLinearColor(0.30f, 0.16f, 0.08f) : FLinearColor(0.16f, 0.155f, 0.15f);
        const FLinearColor Sky = bEarth ? FLinearColor(0.16f, 0.26f, 0.45f) : Def.BodyID == TEXT("Mars") ? FLinearColor(0.20f, 0.14f, 0.09f) : FLinearColor(0.0f, 0.0f, 0.0f);
        Crew[i]->Place(At, Toward.GetSafeNormal(), Up);
        Crew[i]->SetSurroundings(Up, SunDir, Ground * Day, Sky * Day, White);
    }
}
