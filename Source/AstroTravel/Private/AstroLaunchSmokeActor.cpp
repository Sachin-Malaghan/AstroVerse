// See CLAUDE.md "Missions".
#include "AstroLaunchSmokeActor.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "UObject/ConstructorHelpers.h"

namespace
{
    constexpr int32 MaxPuffs = 520;
    constexpr int32 CustomFloats = 4;
}

AAstroLaunchSmokeActor::AAstroLaunchSmokeActor()
{
    PrimaryActorTick.bCanEverTick = false;
    Tags.Add(TEXT("AstroSolarSystem"));
    Quads = CreateDefaultSubobject<UInstancedStaticMeshComponent>(TEXT("Puffs"));
    RootComponent = Quads;
    static ConstructorHelpers::FObjectFinder<UStaticMesh> Plane(TEXT("/Engine/BasicShapes/Plane.Plane"));
    Quads->SetStaticMesh(Plane.Object);
    Quads->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    Quads->SetCastShadow(false);
    Quads->bNeverDistanceCull = true;
    Quads->NumCustomDataFloats = CustomFloats;
    Quads->SetTranslucentSortPriority(1);
}

void AAstroLaunchSmokeActor::BeginPlay()
{
    Super::BeginPlay();
    Random.Initialize(19690716);
    if (UMaterialInterface* Material = LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Rendering/Materials/M_LaunchSmoke.M_LaunchSmoke")))
    {
        MID = UMaterialInstanceDynamic::Create(Material, this);
        Quads->SetMaterial(0, MID);
    }
    TArray<FTransform> Hidden;
    Hidden.Init(FTransform(FQuat::Identity, FVector::ZeroVector, FVector::ZeroVector), MaxPuffs);
    Quads->AddInstances(Hidden, false);
}

void AAstroLaunchSmokeActor::SetSite(const FAstroVector3d& PadBase, const FAstroVector3d& InUp, const FAstroVector3d& InEast, const FAstroVector3d& InNorth)
{
    Pad = PadBase;
    Up = InUp;
    East = InEast;
    North = InNorth;
    Puffs.Reset();
    bHasLast = false;
}

void AAstroLaunchSmokeActor::Add(const FPuff& Puff)
{
    if (Puffs.Num() >= MaxPuffs)
    {
        // Recycle whichever has least life left.
        int32 Oldest = 0;
        for (int32 i = 1; i < Puffs.Num(); ++i)
        {
            if (Puffs[i].Age / Puffs[i].Life > Puffs[Oldest].Age / Puffs[Oldest].Life) { Oldest = i; }
        }
        Puffs[Oldest] = Puff;
        return;
    }
    Puffs.Add(Puff);
}

void AAstroLaunchSmokeActor::EmitGround(float DeltaSeconds, float Power)
{
    GroundDebt += DeltaSeconds * 34.0 * Power;
    while (GroundDebt >= 1.0)
    {
        GroundDebt -= 1.0;
        // The flame trench throws most of it out two ways; the rest spreads all round.
        const bool bTrench = Random.FRand() < 0.86f;
        const double Side = Random.FRand() < 0.5f ? -1.0 : 1.0;
        const double Angle = bTrench ? (Side > 0 ? 0.0 : UE_PI) + Random.FRandRange(-0.28f, 0.28f) : Random.FRand() * UE_TWO_PI;
        const FAstroVector3d Out = North * FMath::Cos(Angle) + East * FMath::Sin(Angle);
        FPuff P;
        P.bGround = true;
        P.Position = Pad + Out * Random.FRandRange(8.0f, 26.0f) + Up * Random.FRandRange(2.0f, 9.0f);
        P.Velocity = Out * (Random.FRandRange(14.0f, 36.0f) * (bTrench ? 1.5 : 0.4)) + Up * Random.FRandRange(1.5f, 7.0f);
        P.Size = Random.FRandRange(9.0f, 16.0f);
        P.EndSize = Random.FRandRange(55.0f, 95.0f);
        P.Life = Random.FRandRange(12.0f, 20.0f);
        P.Seed = Random.FRand();
        P.Heat = 0.75f * Power;
        P.Whiteness = Random.FRandRange(0.82f, 1.0f);
        P.Opacity = 0.85f;
        Add(P);
    }
}

void AAstroLaunchSmokeActor::EmitTrail(const FAstroVector3d& Nozzle, const FAstroVector3d& Backward, double SizeM, double Altitude, float Whiteness)
{
    if (!bHasLast)
    {
        Last = Nozzle;
        bHasLast = true;
        return;
    }
    const FAstroVector3d Step = Nozzle - Last;
    const double Distance = Step.Length();
    // Overlapping puffs; the faster we go, the bigger and sparser, up to a budget per frame.
    const double Spacing = FMath::Max(SizeM * 0.55, Distance / 14.0);
    if (Distance < Spacing)
    {
        return;
    }
    const float Thin = static_cast<float>(FMath::Exp(-Altitude / 24000.0)); // thinner air, wider and fainter
    const int32 Count = FMath::FloorToInt32(Distance / Spacing);
    for (int32 i = 1; i <= Count; ++i)
    {
        FPuff P;
        P.Position = Last + Step * (i * Spacing / Distance) + Backward * (SizeM * 1.5);
        P.Velocity = Backward * 9.0 + East * Random.FRandRange(-2.0f, 2.0f) + North * Random.FRandRange(-2.0f, 2.0f);
        P.Size = FMath::Max(SizeM, Spacing * 1.25);
        P.EndSize = P.Size * Random.FRandRange(2.6f, 3.8f) / FMath::Max(Thin, 0.35f);
        P.Life = Random.FRandRange(7.0f, 11.0f);
        P.Seed = Random.FRand();
        P.Heat = 0.9f;
        P.Whiteness = Whiteness;
        P.Opacity = 0.7f * Thin;
        Add(P);
    }
    Last = Last + Step * (Count * Spacing / Distance);
}

void AAstroLaunchSmokeActor::UpdatePuffs(float DeltaSeconds, TFunctionRef<FVector(const FAstroVector3d&)> ToEngine, const FVector& Camera,
    const FRotator& View, const FVector& ToSun, double SunLux, double SkyNits, double White)
{
    for (int32 i = Puffs.Num() - 1; i >= 0; --i)
    {
        FPuff& P = Puffs[i];
        P.Age += DeltaSeconds;
        if (P.Age >= P.Life)
        {
            Puffs.RemoveAtSwap(i);
            continue;
        }
        P.Position += P.Velocity * DeltaSeconds;
        P.Velocity = P.Velocity * FMath::Exp((P.bGround ? -0.42 : -0.9) * DeltaSeconds);
        if (P.bGround)
        {
            P.Velocity += Up * (1.1 * DeltaSeconds); // hot steam rises
        }
        P.Heat *= FMath::Exp((P.bGround ? -1.3f : -3.5f) * DeltaSeconds);
    }

    Order.Reset();
    for (int32 i = 0; i < Puffs.Num(); ++i)
    {
        Order.Emplace(-FVector::DistSquared(ToEngine(Puffs[i].Position), Camera), i);
    }
    Order.Sort([](const TPair<double, int32>& A, const TPair<double, int32>& B) { return A.Key < B.Key; }); // far to near

    const FMatrix ViewAxes = FRotationMatrix(View); // X forward, Y right, Z up
    const FQuat Facing = FRotationMatrix::MakeFromZX(-ViewAxes.GetScaledAxis(EAxis::X), ViewAxes.GetScaledAxis(EAxis::Y)).ToQuat();
    TArray<FTransform> Transforms;
    const int32 Draw = FMath::Max(Puffs.Num(), DrawnLast);
    Transforms.Init(FTransform(FQuat::Identity, FVector::ZeroVector, FVector::ZeroVector), Draw);
    for (int32 k = 0; k < Puffs.Num(); ++k)
    {
        const FPuff& P = Puffs[Order[k].Value];
        const float U = P.Age / P.Life;
        const double Size = FMath::Lerp(P.Size, P.EndSize, FMath::Pow(U, 0.6f));
        FVector At = ToEngine(P.Position);
        // Puffs swell past the camera: fade them out rather than slice through it.
        const double Near = FVector::Dist(At, Camera) / 100.0;
        const float Close = static_cast<float>(FMath::Clamp((Near - Size * 0.35) / (Size * 0.6), 0.0, 1.0));
        Transforms[k] = FTransform(Facing, At, FVector(Size)); // the engine plane is 1 m
        const float Data[CustomFloats] = { P.Opacity * Close * FMath::Clamp(U * 9.0f, 0.0f, 1.0f) * FMath::Square(1.0f - U), P.Seed, P.Heat, P.Whiteness };
        Quads->SetCustomData(k, MakeArrayView(Data, CustomFloats), false);
    }
    if (Draw > 0)
    {
        Quads->BatchUpdateInstancesTransforms(0, Transforms, true, true, true);
    }
    DrawnLast = Puffs.Num();
    if (MID)
    {
        const FVector S(FVector::DotProduct(ToSun, ViewAxes.GetScaledAxis(EAxis::Y)), FVector::DotProduct(ToSun, ViewAxes.GetScaledAxis(EAxis::Z)),
            -FVector::DotProduct(ToSun, ViewAxes.GetScaledAxis(EAxis::X)));
        MID->SetVectorParameterValue(TEXT("SunView"), FLinearColor(S.X, S.Y, S.Z, 0.0f));
        MID->SetScalarParameterValue(TEXT("SunLux"), static_cast<float>(SunLux));
        MID->SetScalarParameterValue(TEXT("SkyNits"), static_cast<float>(SkyNits));
        MID->SetScalarParameterValue(TEXT("White"), static_cast<float>(White));
    }
}
