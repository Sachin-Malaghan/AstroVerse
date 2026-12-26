// See CLAUDE.md "Missions" and "Vehicles".
#include "AstroMissionActors.h"
#include "AstroVehicleData.h"
#include "Components/StaticMeshComponent.h"
#include "Components/SpotLightComponent.h"
#include "Components/PointLightComponent.h"
#include "Engine/World.h"
#include "Engine/StaticMesh.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "UObject/ConstructorHelpers.h"

namespace
{
    const TCHAR* HullPath = TEXT("/Game/Rendering/Materials/M_ShipHull.M_ShipHull");
    const TCHAR* PlumePath = TEXT("/Game/Rendering/Materials/M_Exhaust.M_Exhaust");

    const FLinearColor White(0.78f, 0.78f, 0.8f);
    const FLinearColor Dark(0.05f, 0.05f, 0.055f);
    const FLinearColor Grey(0.35f, 0.36f, 0.38f);
    const FLinearColor Gold(0.75f, 0.52f, 0.16f);
    const FLinearColor Steel(0.5f, 0.5f, 0.52f);

    struct FShapes
    {
        UStaticMesh* Cylinder = nullptr;
        UStaticMesh* Cone = nullptr;
        UStaticMesh* Cube = nullptr;
        UStaticMesh* Sphere = nullptr;
    };

    FShapes LoadShapes()
    {
        static ConstructorHelpers::FObjectFinder<UStaticMesh> Cylinder(TEXT("/Engine/BasicShapes/Cylinder.Cylinder"));
        static ConstructorHelpers::FObjectFinder<UStaticMesh> Cone(TEXT("/Engine/BasicShapes/Cone.Cone"));
        static ConstructorHelpers::FObjectFinder<UStaticMesh> Cube(TEXT("/Engine/BasicShapes/Cube.Cube"));
        static ConstructorHelpers::FObjectFinder<UStaticMesh> Sphere(TEXT("/Engine/BasicShapes/Sphere.Sphere"));
        return FShapes{ Cylinder.Object, Cone.Object, Cube.Object, Sphere.Object };
    }

    // Engine basic shapes are 100 units across, centred on their pivot.
    UStaticMeshComponent* MakePart(AActor* Owner, USceneComponent* Parent, const TCHAR* Name, UStaticMesh* Mesh,
        const FVector& CentreM, const FVector& SizeM, const FRotator& Rotation)
    {
        UStaticMeshComponent* C = Owner->CreateDefaultSubobject<UStaticMeshComponent>(Name);
        C->SetupAttachment(Parent);
        C->SetStaticMesh(Mesh);
        C->SetRelativeLocationAndRotation(CentreM * 100.0, Rotation);
        C->SetRelativeScale3D(SizeM);
        C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
        C->SetCastShadow(true);
        C->bNeverDistanceCull = true;
        return C;
    }

    void ApplyColours(AActor* Owner, TArray<TPair<TObjectPtr<UStaticMeshComponent>, FLinearColor>>& Pending)
    {
        UMaterialInterface* Hull = LoadObject<UMaterialInterface>(nullptr, HullPath);
        if (!Hull)
        {
            return;
        }
        TMap<uint32, UMaterialInstanceDynamic*> ByColour;
        for (const TPair<TObjectPtr<UStaticMeshComponent>, FLinearColor>& P : Pending)
        {
            const uint32 Key = P.Value.ToFColor(true).DWColor();
            UMaterialInstanceDynamic*& MID = ByColour.FindOrAdd(Key);
            if (!MID)
            {
                MID = UMaterialInstanceDynamic::Create(Hull, Owner);
                MID->SetVectorParameterValue(TEXT("Color"), P.Value);
                MID->SetScalarParameterValue(TEXT("Metallic"), P.Value == Gold ? 0.9f : 0.3f);
                MID->SetScalarParameterValue(TEXT("Roughness"), P.Value == Gold ? 0.35f : 0.5f);
            }
            P.Key->SetMaterial(0, MID);
        }
        Pending.Reset();
    }

    UMaterialInstanceDynamic* MakePlumeMID(AActor* Owner, UStaticMeshComponent* C)
    {
        UMaterialInterface* Base = LoadObject<UMaterialInterface>(nullptr, PlumePath);
        if (!Base)
        {
            return nullptr;
        }
        UMaterialInstanceDynamic* MID = UMaterialInstanceDynamic::Create(Base, Owner);
        C->SetMaterial(0, MID);
        return MID;
    }
}

// ---------------------------------------------------------------------------- plumes

namespace
{
    // Raymarched exhaust (Plume.hlsl) in a box behind the nozzle; Axis = local +Z toward the nozzle.
    struct FVolumePlume { double RadiusM; double LengthM; double Spread; float Diamonds; float Rough; FLinearColor Core; FLinearColor Outer; };

    UMaterialInstanceDynamic* MakeVolumeMID(AActor* Owner, UStaticMeshComponent* C)
    {
        UMaterialInterface* Base = LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Rendering/Materials/M_Plume.M_Plume"));
        UMaterialInstanceDynamic* MID = Base ? UMaterialInstanceDynamic::Create(Base, Owner) : nullptr;
        if (MID) { C->SetMaterial(0, MID); }
        return MID;
    }

    // Exit and Forward (out of the nozzle, back toward the vehicle) in the parent's frame, metres.
    void SetVolumePlume(UStaticMeshComponent* C, UMaterialInstanceDynamic* MID, const FVector& ExitM, const FQuat& Rotation, const FVolumePlume& P)
    {
        const double X = P.LengthM / P.RadiusM;
        const double Width = 2.0 * FMath::Min(1.75 * (1.0 + P.Spread * X * 0.75), X);
        C->SetRelativeLocationAndRotation((ExitM - Rotation.GetAxisZ() * (P.LengthM * 0.5)) * 100.0, Rotation);
        C->SetRelativeScale3D(FVector(Width * P.RadiusM, Width * P.RadiusM, P.LengthM));
        if (MID)
        {
            MID->SetVectorParameterValue(TEXT("Size"), FLinearColor(Width, Width, X));
            MID->SetScalarParameterValue(TEXT("Spread"), P.Spread);
            MID->SetScalarParameterValue(TEXT("Diamonds"), P.Diamonds);
            MID->SetScalarParameterValue(TEXT("Rough"), P.Rough);
            MID->SetVectorParameterValue(TEXT("Core"), P.Core);
            MID->SetVectorParameterValue(TEXT("Outer"), P.Outer);
            MID->SetScalarParameterValue(TEXT("Seconds"), static_cast<float>(FMath::Fmod(C->GetWorld()->GetRealTimeSeconds(), 300.0)));
        }
    }

    UPointLightComponent* MakeFlameLight(AActor* Owner, USceneComponent* Parent)
    {
        UPointLightComponent* L = NewObject<UPointLightComponent>(Owner);
        L->SetupAttachment(Parent);
        L->SetIntensityUnits(ELightUnits::Candelas);
        L->SetCastShadows(false);
        L->SetVisibility(false);
        L->RegisterComponent();
        return L;
    }
}

// ---------------------------------------------------------------------------- rocket

namespace
{
    // Plume look per propellant: outer colour/brightness, core colour/brightness, sea-level
    // length and width in exit radii.
    struct FPlumeLook { FLinearColor Outer; float OuterGain; FLinearColor Core; float CoreGain; float Length; float Width; };
    FPlumeLook LookOf(EAstroPlumeKind Kind)
    {
        switch (Kind)
        {
        case EAstroPlumeKind::Solid:      return { FLinearColor(1.0f, 0.74f, 0.42f), 2.6f, FLinearColor(1.0f, 0.93f, 0.8f), 5.0f, 40.0f, 4.4f };
        case EAstroPlumeKind::Kerolox:    return { FLinearColor(1.0f, 0.5f, 0.16f), 2.1f, FLinearColor(1.0f, 0.86f, 0.6f), 4.5f, 40.0f, 5.0f };
        case EAstroPlumeKind::Hydrolox:   return { FLinearColor(0.65f, 0.72f, 1.0f), 0.35f, FLinearColor(0.9f, 0.85f, 1.0f), 1.3f, 12.0f, 2.2f };
        default:                          return { FLinearColor(1.0f, 0.45f, 0.2f), 0.6f, FLinearColor(1.0f, 0.72f, 0.45f), 1.5f, 18.0f, 2.6f };
        }
    }
}

AAstroRocketActor::AAstroRocketActor()
{
    PrimaryActorTick.bCanEverTick = false;
    Tags.Add(TEXT("AstroSolarSystem"));
    Root = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
    RootComponent = Root;
    PadRoot = CreateDefaultSubobject<USceneComponent>(TEXT("Pad"));
    PadRoot->SetupAttachment(Root);
    PadRoot->SetUsingAbsoluteLocation(true);
    PadRoot->SetUsingAbsoluteRotation(true);
}

void AAstroRocketActor::BeginPlay()
{
    Super::BeginPlay();
}

UStaticMeshComponent* AAstroRocketActor::NewPart(USceneComponent* Parent, UStaticMesh* Mesh, const FVector& CentreM, const FVector& Scale, const FRotator& Rotation)
{
    UStaticMeshComponent* C = NewObject<UStaticMeshComponent>(this);
    C->SetupAttachment(Parent);
    C->SetStaticMesh(Mesh);
    C->SetRelativeLocationAndRotation(CentreM * 100.0, Rotation);
    C->SetRelativeScale3D(Scale);
    C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    C->SetCastShadow(true);
    C->bNeverDistanceCull = true;
    C->RegisterComponent();
    Keep.Add(C);
    return C;
}

int32 AAstroRocketActor::FindOrAddGroup(FName Name, double SeparateAt, const FVector& Push)
{
    for (int32 i = 0; i < Groups.Num(); ++i)
    {
        // Parts of one group that separate at different times or push different ways (left and
        // right boosters) get their own roots.
        if (Groups[i].Name == Name && Groups[i].SeparateAt == SeparateAt && Groups[i].PushMS.Equals(Push))
        {
            return i;
        }
    }
    FGroup G;
    G.Name = Name;
    G.SeparateAt = SeparateAt;
    G.PushMS = Push;
    G.Root = NewObject<USceneComponent>(this);
    G.Root->SetupAttachment(Root);
    G.Root->RegisterComponent();
    Keep.Add(G.Root);
    return Groups.Add(G);
}

bool AAstroRocketActor::BuildVehicle(FName Vehicle)
{
    const FAstroVehicleRow* Row = FAstroVehicleCatalog::Find(Vehicle);
    const TArray<const FAstroVehiclePartRow*> PartRows = FAstroVehicleCatalog::Parts(Vehicle);
    if (!Row || PartRows.Num() == 0)
    {
        return false;
    }
    FBox Craft(ForceInit);
    for (const FAstroVehiclePartRow* P : PartRows)
    {
        UStaticMesh* Mesh = LoadObject<UStaticMesh>(nullptr, *P->Mesh);
        if (!Mesh)
        {
            UE_LOG(LogTemp, Warning, TEXT("AstroVehicle %s: mesh %s not found"), *Vehicle.ToString(), *P->Mesh);
            continue;
        }
        const int32 G = FindOrAddGroup(P->Group, P->SeparateAtS, P->SeparationPushMS);
        NewPart(Groups[G].Root, Mesh, FVector::ZeroVector, FVector::OneVector);
        if (P->SeparateAtS < 0.0)
        {
            Craft += Mesh->GetBoundingBox();
        }
    }
    CraftCentreM = Craft.IsValid ? Craft.GetCenter() / 100.0 : FVector(0, 0, Row->HeightM * 0.8);

    CraftSizeM = Craft.IsValid ? Craft.GetSize().GetMax() / 100.0 : 40.0;

    const FShapes S = LoadShapes();
    for (const FAstroVehicleEngineRow* E : FAstroVehicleCatalog::Engines(Vehicle))
    {
        int32 G = INDEX_NONE;
        for (int32 i = 0; i < Groups.Num() && G == INDEX_NONE; ++i)
        {
            // The engine's group; with split groups (left / right boosters) the one on its side.
            if (Groups[i].Name == E->Group && (Groups[i].PushMS.Size2D() < 0.01 || FVector::DotProduct(Groups[i].PushMS * FVector(1, 1, 0), E->ExitM) > 0.0))
            {
                G = i;
            }
        }
        if (G == INDEX_NONE)
        {
            continue;
        }
        // Engines burning together share one flame: a cluster, with a bright core at each nozzle.
        FPlume* P = Plumes.FindByPredicate([&](const FPlume& O)
            { return O.Group == G && O.Kind == static_cast<uint8>(E->Kind) && O.Start == E->BurnStartS && O.End == E->BurnEndS; });
        if (!P)
        {
            P = &Plumes.AddDefaulted_GetRef();
            P->Group = G;
            P->Kind = static_cast<uint8>(E->Kind);
            P->Start = E->BurnStartS;
            P->End = E->BurnEndS;
            P->Outer = NewPart(Groups[G].Root, S.Cube, E->ExitM, FVector::OneVector);
            P->Outer->SetCastShadow(false);
            P->Outer->SetVisibility(false);
            P->OuterMID = MakeVolumeMID(this, P->Outer);
            Keep.Add(P->OuterMID);
        }
        FNozzle N;
        N.ExitM = E->ExitM;
        N.RadiusM = E->ExitRadiusM;
        N.Core = NewPart(Groups[G].Root, S.Cone, E->ExitM, FVector::OneVector);
        N.Core->SetCastShadow(false);
        N.Core->SetVisibility(false);
        N.MID = MakePlumeMID(this, N.Core);
        Keep.Add(N.MID);
        P->Nozzles.Add(N);
    }
    for (FPlume& P : Plumes)
    {
        FVector Sum = FVector::ZeroVector;
        double Area = 0.0;
        for (const FNozzle& N : P.Nozzles)
        {
            Sum += N.ExitM;
            Area += N.RadiusM * N.RadiusM;
        }
        P.ExitM = Sum / P.Nozzles.Num();
        P.AreaM2 = Area;
        for (const FNozzle& N : P.Nozzles)
        {
            P.RadiusM = FMath::Max(P.RadiusM, FVector::Dist(N.ExitM, P.ExitM) * 0.9 + N.RadiusM);
        }
    }
    FlameLight = MakeFlameLight(this, Root);

    // Pad: the vehicle's platform mesh, or our generic deck, pedestal and tower.
    UStaticMesh* PadMesh = Row->PadMesh.IsEmpty() ? nullptr : LoadObject<UStaticMesh>(nullptr, *Row->PadMesh);
    TowerAzimuth = FMath::DegreesToRadians(Row->PadYawDeg); // the platform's tower stands on its +X side
    bLaunchTower = PadMesh != nullptr;
    if (PadMesh)
    {
        NewPart(PadRoot, PadMesh, FVector::ZeroVector, FVector::OneVector, FRotator(0, Row->PadYawDeg, 0));
        bOwnGrounds = PadMesh->GetBoundingBox().GetExtent().X > 9000.0; // a whole launch complex, not just a platform
    }
    else
    {
        BuildGenericPad(Row->PadDeckHeightM);
    }
    BuildApron();
    ApplyColours(this, PendingColours);
    return true;
}

bool AAstroRocketActor::GetTrail(double MissionTime, double& OutSizeM, float& OutWhiteness) const
{
    double Area = 0.0, Whiteness = 0.0;
    for (const FPlume& P : Plumes)
    {
        const EAstroPlumeKind Kind = static_cast<EAstroPlumeKind>(P.Kind);
        if (MissionTime < P.Start || MissionTime >= P.End || Kind == EAstroPlumeKind::Hydrolox)
        {
            continue;
        }
        // Solids leave a thick white trail; kerosene a thinner, sootier one.
        const double A = P.AreaM2 * (Kind == EAstroPlumeKind::Solid ? 1.0 : 0.35);
        Area += A;
        Whiteness += A * (Kind == EAstroPlumeKind::Solid ? 1.0 : 0.45);
    }
    OutSizeM = 4.5 * FMath::Sqrt(Area);
    OutWhiteness = Area > 0.0 ? static_cast<float>(Whiteness / Area) : 1.0f;
    return Area > 0.1;
}

void AAstroRocketActor::BuildApron()
{
    // Concrete hardstand under the platform, reaching below any unevenness of the ground, with the
    // crawlerway leading off and floodlight masts at the corners.
    const FShapes S = LoadShapes();
    const FLinearColor Concrete(0.46f, 0.45f, 0.42f), Road(0.30f, 0.28f, 0.25f), Mast(0.5f, 0.5f, 0.52f);
    auto Add = [this](UStaticMesh* Mesh, const FVector& CentreM, const FVector& SizeM, const FLinearColor& Colour)
    {
        PendingColours.Emplace(NewPart(PadRoot, Mesh, CentreM, SizeM), Colour);
    };
    Add(S.Cylinder, FVector(0, 0, -9.0), FVector(230.0, 230.0, 18.0), Concrete);
    Add(S.Cylinder, FVector(0, 0, -9.6), FVector(270.0, 270.0, 17.0), Road);
    Add(S.Cube, FVector(0, 0, 0.06), FVector(26.0, 150.0, 0.1), FLinearColor(0.12f, 0.11f, 0.1f)); // scorched flame path
    Add(S.Cube, FVector(320.0, 0, -9.7), FVector(420.0, 40.0, 17.0), Road);
    for (int32 k = 0; k < 4 && !bOwnGrounds; ++k)
    {
        const double A = k * UE_HALF_PI + UE_PI / 4.0;
        Add(S.Cylinder, FVector(FMath::Cos(A) * 96.0, FMath::Sin(A) * 96.0, 70.0), FVector(1.1, 1.1, 140.0), Mast); // lightning masts
    }
}

void AAstroRocketActor::BuildGenericPad(double DeckHeightM)
{
    const FShapes S = LoadShapes();
    const FLinearColor Rust(0.35f, 0.12f, 0.08f);
    auto Add = [this](UStaticMesh* Mesh, const FVector& CentreM, const FVector& SizeM, const FLinearColor& Colour)
    {
        PendingColours.Emplace(NewPart(PadRoot, Mesh, CentreM, SizeM), Colour);
    };
    Add(S.Cube, FVector(0, 0, -1.8), FVector(40.0, 40.0, 3.0), Grey);
    Add(S.Cube, FVector(0, 12, -1.9), FVector(8.0, 18.0, 3.0), Dark);
    Add(S.Cube, FVector(-11.0, 0, 38.0), FVector(4.0, 4.0, 80.0), Rust);
    Add(S.Cube, FVector(-7.0, 0, 50.0), FVector(8.0, 1.2, 1.2), Rust);
    for (int32 k = 0; k < 4; ++k)
    {
        // Launch pedestal: posts holding the vehicle DeckHeightM above the deck (the flame shows).
        const double A = k * UE_HALF_PI + UE_PI / 4.0;
        Add(S.Cube, FVector(FMath::Cos(A) * 1.5, FMath::Sin(A) * 1.5, DeckHeightM * 0.5), FVector(0.8, 0.8, DeckHeightM), Dark);
        Add(S.Cylinder, FVector(k < 2 ? -16 : 16, k % 2 ? -16 : 16, 45.0), FVector(0.8, 0.8, 90.0), Grey);
    }
}

double AAstroRocketActor::GetFirstSeparation() const
{
    double First = -1.0;
    for (const FGroup& G : Groups)
    {
        if (G.SeparateAt >= 0.0 && (First < 0.0 || G.SeparateAt < First))
        {
            First = G.SeparateAt;
        }
    }
    return First;
}

void AAstroRocketActor::SeparateGroup(int32 Index)
{
    FGroup& G = Groups[Index];
    G.bSeparated = true;
    G.Root->SetUsingAbsoluteLocation(true);
    G.Root->SetUsingAbsoluteRotation(true);
}

void AAstroRocketActor::SetGroupTransform(int32 Index, const FVector& Base, const FQuat& Rotation)
{
    if (Groups[Index].bSeparated)
    {
        Groups[Index].Root->SetWorldLocationAndRotation(Base, Rotation);
    }
}

void AAstroRocketActor::SetGroupVisible(int32 Index, bool bVisible)
{
    Groups[Index].Root->SetVisibility(bVisible, true);
    RestorePlumes();
}

void AAstroRocketActor::RestorePlumes()
{
    for (FPlume& P : Plumes)
    {
        const bool bShow = P.bOn && Groups[P.Group].Root->IsVisible();
        P.Outer->SetVisibility(bShow);
        for (const FNozzle& N : P.Nozzles) { N.Core->SetVisibility(bShow); }
    }
}

void AAstroRocketActor::SetRocketTransform(const FVector& Base, const FQuat& Rotation)
{
    SetActorLocationAndRotation(Base, Rotation);
}

void AAstroRocketActor::ApplyPlume(FPlume& P, float Power, float VacuumFraction, double ExposureWhite)
{
    const bool bOn = Power > 0.01f && !Groups[P.Group].bSeparated;
    P.bOn = bOn;
    P.Outer->SetVisibility(bOn);
    for (const FNozzle& N : P.Nozzles) { N.Core->SetVisibility(bOn); }
    if (!bOn)
    {
        return;
    }
    const FPlumeLook L = LookOf(static_cast<EAstroPlumeKind>(P.Kind));
    const float W = static_cast<float>(ExposureWhite) * Power;
    // Sea level: a column held together by the air, with shock diamonds. Thin air: it balloons out
    // and fades until only the nozzle and a faint wide fan are left.
    const float V = FMath::Clamp(VacuumFraction, 0.0f, 1.0f);
    const bool bClean = static_cast<EAstroPlumeKind>(P.Kind) == EAstroPlumeKind::Hydrolox;
    FVolumePlume F;
    F.RadiusM = P.RadiusM;
    F.LengthM = P.RadiusM * L.Length * FMath::Lerp(0.55f, 1.0f, Power) * (1.0f + 0.5f * V);
    F.Spread = FMath::Lerp(bClean ? 0.015f : 0.045f, 0.55f, V * V);
    F.Diamonds = (1.0f - V) * (bClean ? 1.0f : 0.35f);
    F.Rough = bClean ? 0.35f : FMath::Lerp(1.0f, 0.4f, V);
    F.Core = L.Core * (L.CoreGain * W * 0.55f);
    F.Outer = L.Outer * (L.OuterGain * W * FMath::Lerp(0.55f, bClean ? 1.1f : 0.30f, V));
    SetVolumePlume(P.Outer, P.OuterMID, P.ExitM, FQuat::Identity, F);
    for (const FNozzle& N : P.Nozzles)
    {
        const double CoreLen = N.RadiusM * (bClean ? 5.0 : 9.0), CoreWid = N.RadiusM * 1.9;
        N.Core->SetRelativeLocation((N.ExitM - FVector(0, 0, CoreLen * 0.5)) * 100.0);
        N.Core->SetRelativeScale3D(FVector(CoreWid, CoreWid, CoreLen));
        if (N.MID) { N.MID->SetVectorParameterValue(TEXT("Glow"), L.Core * (L.CoreGain * W * 0.7f)); }
    }
    // The flame lights the pad, the smoke's surroundings and the vehicle's tail.
    if (bClean) { return; }
    const double Strength = P.AreaM2 * L.OuterGain * Power * (1.0 - 0.8 * V);
    if (Strength > FlameStrength)
    {
        FlameStrength = Strength;
        FlameAtM = P.ExitM - FVector(0, 0, P.RadiusM * 5.0);
    }
}

void AAstroRocketActor::FinishThrust(double ExposureWhite)
{
    if (FlameLight)
    {
        FlameLight->SetVisibility(FlameStrength > 0.0);
        const float Flicker = 0.92f + 0.08f * FMath::Sin(GetWorld()->GetRealTimeSeconds() * 47.0f) * FMath::Sin(GetWorld()->GetRealTimeSeconds() * 31.0f);
        FlameLight->SetRelativeLocation(FlameAtM * 100.0);
        FlameLight->SetLightColor(FLinearColor(1.0f, 0.62f, 0.32f));
        FlameLight->SetAttenuationRadius(30000.0f);
        FlameLight->SetIntensity(static_cast<float>(FMath::Min(FlameStrength, 24.0) * 22.0 * ExposureWhite * Flicker));
    }
    FlameStrength = 0.0;
}

void AAstroRocketActor::SetThrust(double MissionTime, float Throttle, float VacuumFraction, double ExposureWhite)
{
    for (FPlume& P : Plumes)
    {
        const bool bBurning = MissionTime >= P.Start && MissionTime < P.End;
        ApplyPlume(P, bBurning ? Throttle : 0.0f, VacuumFraction, ExposureWhite);
    }
    FinishThrust(ExposureWhite);
}

void AAstroRocketActor::SetThrustByStage(float Stage1Power, float Stage2Power, float VacuumFraction, double ExposureWhite)
{
    const double First = GetFirstSeparation();
    for (FPlume& P : Plumes)
    {
        ApplyPlume(P, First < 0.0 || P.Start < First ? Stage1Power : Stage2Power, VacuumFraction, ExposureWhite);
    }
    FinishThrust(ExposureWhite);
}

void AAstroRocketActor::SetPadTransform(const FVector& Base, const FQuat& Rotation)
{
    PadRoot->SetWorldLocationAndRotation(Base, Rotation);
}

void AAstroRocketActor::SetPadVisible(bool bVisible)
{
    PadRoot->SetVisibility(bVisible, true);
}

void AAstroRocketActor::SetUpperVisible(bool bVisible)
{
    for (int32 i = 0; i < Groups.Num(); ++i)
    {
        if (Groups[i].SeparateAt < 0.0)
        {
            Groups[i].Root->SetVisibility(bVisible, true);
        }
    }
    RestorePlumes();
}

// ---------------------------------------------------------------------------- ring ship

namespace
{
    const TCHAR* StationLightPath = TEXT("/Game/Rendering/Materials/M_StationLight.M_StationLight");
    const TCHAR* StationGlowPath = TEXT("/Game/Rendering/Materials/M_StationGlow.M_StationGlow");
}

UStaticMeshComponent* AAstroRingShipActor::MeshPart(USceneComponent* Parent, const TCHAR* Name, const TCHAR* Path)
{
    UStaticMeshComponent* C = CreateDefaultSubobject<UStaticMeshComponent>(Name);
    C->SetupAttachment(Parent);
    ConstructorHelpers::FObjectFinder<UStaticMesh> Mesh(Path);
    if (Mesh.Succeeded())
    {
        C->SetStaticMesh(Mesh.Object);
    }
    C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    C->SetCastShadow(true);
    C->bNeverDistanceCull = true;
    return C;
}

void AAstroRingShipActor::AddNavLight(USceneComponent* Parent, const TCHAR* Name, const FVector& PosM, float SizeM, const FLinearColor& Colour, float Brightness, uint8 Pattern, float Phase)
{
    static ConstructorHelpers::FObjectFinder<UStaticMesh> Sphere(TEXT("/Engine/BasicShapes/Sphere.Sphere"));
    UStaticMeshComponent* C = MakePart(this, Parent, Name, Sphere.Object, PosM, FVector(SizeM), FRotator::ZeroRotator);
    C->SetCastShadow(false);
    NavHalos.Add(C);
    FNavLight L;
    L.Halo = C;
    L.Colour = Colour;
    L.Brightness = Brightness;
    L.Pattern = Pattern;
    L.Phase = Phase;
    NavLights.Add(L);
}

void AAstroRingShipActor::AddFlood(const TCHAR* Name, const FVector& PosM, const FRotator& Aim)
{
    // Floodlights on the hull: invisible against sunlight, they light the ship in Earth's shadow.
    USpotLightComponent* S = CreateDefaultSubobject<USpotLightComponent>(Name);
    S->SetupAttachment(Root);
    S->SetRelativeLocationAndRotation(PosM * 100.0, Aim);
    S->SetIntensityUnits(ELightUnits::Candelas);
    S->SetIntensity(60000.0f);
    S->SetAttenuationRadius(40000.0f);
    S->SetInnerConeAngle(18.0f);
    S->SetOuterConeAngle(34.0f);
    S->SetLightColor(FLinearColor(1.0f, 0.93f, 0.82f));
    S->SetCastShadows(false);
    Floods.Add(S);
}

AAstroRingShipActor::AAstroRingShipActor()
{
    PrimaryActorTick.bCanEverTick = true;
    Tags.Add(TEXT("AstroSolarSystem"));
    Root = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
    RootComponent = Root;
    const FShapes S = LoadShapes();

    // Hull: spine, modules, docking node, truss, solar wings, radiators, tanks and engines.
    MeshPart(Root, TEXT("Core"), TEXT("/Game/Vehicles/Odyssey/Core/SM_Core.SM_Core"));
    WindowMeshes.Add(MeshPart(Root, TEXT("CoreWindows"), TEXT("/Game/Vehicles/Odyssey/CoreWindows/SM_CoreWindows.SM_CoreWindows")));

    // The habitat ring, its spokes and hub spin together.
    RingRoot = CreateDefaultSubobject<USceneComponent>(TEXT("Ring"));
    RingRoot->SetupAttachment(Root);
    MeshPart(RingRoot, TEXT("RingHull"), TEXT("/Game/Vehicles/Odyssey/Ring/SM_Ring.SM_Ring"));
    WindowMeshes.Add(MeshPart(RingRoot, TEXT("RingWindows"), TEXT("/Game/Vehicles/Odyssey/RingWindows/SM_RingWindows.SM_RingWindows")));
    for (UStaticMeshComponent* W : WindowMeshes)
    {
        W->SetCastShadow(false);
    }

    // Inside faces of the three engine bells: they glow with thrust.
    HotMesh = MeshPart(Root, TEXT("Hot"), TEXT("/Game/Vehicles/Odyssey/Hot/SM_Hot.SM_Hot"));
    for (int32 k = 0; k < 3; ++k)
    {
        const double A = k * UE_TWO_PI / 3.0;
        UStaticMeshComponent* P = MakePart(this, Root, *FString::Printf(TEXT("ShipPlume%d"), k), S.Cube,
            FVector(EngineExitX, FMath::Sin(A) * EngineRadius, FMath::Cos(A) * EngineRadius), FVector::OneVector, FRotator::ZeroRotator);
        P->SetCastShadow(false);
        P->SetVisibility(false);
        EnginePlumes.Add(P);
    }

    // Navigation lights: red to port, green to starboard and white on the radiator tips; white
    // double-flash strobes fore, aft and round the ring; a green docking ring round the front port.
    const double Tip = 86.5;
    auto Around = [](double X, double Radius, double Angle) { return FVector(X, FMath::Sin(Angle) * Radius, FMath::Cos(Angle) * Radius); };
    for (int32 k = 0; k < 6; ++k)
    {
        const FVector At = Around(-258.0, Tip, k * UE_PI / 3.0 + UE_PI / 6.0);
        const FLinearColor C = At.Y < -80.0 ? FLinearColor(1.0f, 0.08f, 0.05f) : At.Y > 80.0 ? FLinearColor(0.1f, 1.0f, 0.2f) : FLinearColor::White;
        AddNavLight(Root, *FString::Printf(TEXT("NavTip%d"), k), At, 2.6f, C, 2.2f, 0, 0.0f);
    }
    AddNavLight(Root, TEXT("StrobeFore"), FVector(82, 0, 23.6), 3.0f, FLinearColor(0.9f, 0.95f, 1.0f), 9.0f, 1, 0.0f);
    AddNavLight(Root, TEXT("StrobeAft"), FVector(-272, 0, 17.0), 3.0f, FLinearColor(0.9f, 0.95f, 1.0f), 9.0f, 1, 0.5f);
    for (int32 k = 0; k < 5; ++k)
    {
        AddNavLight(RingRoot, *FString::Printf(TEXT("RingStrobe%d"), k), Around(0.0, RingRadius + 1.5, k * UE_TWO_PI / 5.0 + UE_PI / 20.0),
            2.4f, FLinearColor(0.9f, 0.95f, 1.0f), 7.0f, 1, 0.12f * k);
    }
    for (int32 k = 0; k < 8; ++k)
    {
        AddNavLight(Root, *FString::Printf(TEXT("DockLight%d"), k), Around(DockingPortX - 1.4, 3.6, k * UE_TWO_PI / 8.0),
            0.7f, FLinearColor(0.2f, 1.0f, 0.35f), 2.5f, 2, 0.0f);
    }

    // Docking floods on the boom, shining back over the dust shield.
    for (int32 k = 0; k < 4; ++k)
    {
        const double A = UE_HALF_PI * k + UE_PI / 4.0;
        AddFlood(*FString::Printf(TEXT("FloodShield%d"), k), Around(196.0, 6.5, A), FVector(-22.0, FMath::Sin(A) * 17.0, FMath::Cos(A) * 17.0).Rotation());
    }
    // Floodlights: along the command hull, on the ring's spokes, and over the tanks and engines.
    for (int32 k = 0; k < 4; ++k)
    {
        const FQuat Q = FQuat(FVector::XAxisVector, UE_HALF_PI * k + UE_PI / 4.0);
        AddFlood(*FString::Printf(TEXT("FloodFore%d"), k), Q.RotateVector(FVector(60, 0, 34)), (Q * FRotator(-24, 0, 0).Quaternion()).Rotator());
        AddFlood(*FString::Printf(TEXT("FloodAft%d"), k), Q.RotateVector(FVector(-30, 0, 44)), (Q * FRotator(-9, 180, 0).Quaternion()).Rotator());
    }
}

void AAstroRingShipActor::BeginPlay()
{
    Super::BeginPlay();
    for (UStaticMeshComponent* P : EnginePlumes)
    {
        PlumeMIDs.Add(MakeVolumeMID(this, P));
    }
    EngineLight = MakeFlameLight(this, Root);
    if (UMaterialInterface* Hot = LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Vehicles/Hardware/MI_HW_Hot.MI_HW_Hot")))
    {
        HotMID = UMaterialInstanceDynamic::Create(Hot, this);
        HotMesh->SetMaterial(0, HotMID);
    }
    if (UMaterialInterface* Light = LoadObject<UMaterialInterface>(nullptr, StationLightPath))
    {
        for (UStaticMeshComponent* W : WindowMeshes)
        {
            UMaterialInstanceDynamic* MID = UMaterialInstanceDynamic::Create(Light, this);
            for (int32 i = 0; i < FMath::Max(1, W->GetNumMaterials()); ++i)
            {
                W->SetMaterial(i, MID);
            }
            WindowMIDs.Add(MID);
        }
    }
    if (UMaterialInterface* Glow = LoadObject<UMaterialInterface>(nullptr, StationGlowPath))
    {
        for (FNavLight& L : NavLights)
        {
            L.MID = UMaterialInstanceDynamic::Create(Glow, this);
            L.Halo->SetMaterial(0, L.MID);
            NavMIDs.Add(L.MID);
        }
    }
}

void AAstroRingShipActor::Tick(float DeltaSeconds)
{
    Super::Tick(DeltaSeconds);
    Clock += DeltaSeconds;
    RingAngle = FMath::Fmod(RingAngle + RingRpm * 6.0f * DeltaSeconds, 360.0f);
    RingRoot->SetRelativeRotation(FRotator(0, 0, RingAngle));

    // Cabin light through the windows, held at a fixed share of the exposure white so the lit
    // decks always read (physically they would vanish against sunlit hull - a cinematic choice,
    // like the star brightness).
    const float W = static_cast<float>(White);
    const float Cabin = W * 0.32f;
    for (UMaterialInstanceDynamic* MID : WindowMIDs)
    {
        MID->SetVectorParameterValue(TEXT("Glow"), FLinearColor(1.0f, 0.78f, 0.5f) * Cabin);
    }
    for (FNavLight& L : NavLights)
    {
        float On = 1.0f;
        const float T = FMath::Fmod(Clock + L.Phase * 1.3f, 1.3f);
        if (L.Pattern == 1)
        {
            On = (T < 0.05f || (T > 0.17f && T < 0.22f)) ? 1.0f : 0.0f; // double flash
        }
        else if (L.Pattern == 2)
        {
            On = 0.35f + 0.65f * (0.5f + 0.5f * FMath::Sin(Clock * 3.0f)); // slow breathing
        }
        L.Halo->SetVisibility(On > 0.01f);
        if (L.MID)
        {
            L.MID->SetVectorParameterValue(TEXT("Glow"), L.Colour * (W * L.Brightness * On));
        }
    }
}

void AAstroRingShipActor::SetShipTransform(const FVector& Centre, const FQuat& Rotation)
{
    SetActorLocationAndRotation(Centre, Rotation);
}

void AAstroRingShipActor::SetEngines(float Power, double ExposureWhite)
{
    White = ExposureWhite;
    // Held at a fixed share of the exposure white, like the windows: real floodlights would vanish
    // in sunlight, and burn the hull out in the long exposures between the stars.
    for (USpotLightComponent* S : Floods)
    {
        S->SetIntensity(static_cast<float>(900.0 * ExposureWhite));
    }
    // Fusion exhaust: a long, narrow, almost laminar jet, white-blue at the throat fading to violet.
    const float W = static_cast<float>(ExposureWhite) * Power;
    for (int32 k = 0; k < EnginePlumes.Num(); ++k)
    {
        EnginePlumes[k]->SetVisibility(Power > 0.01f);
        if (Power > 0.01f && PlumeMIDs.IsValidIndex(k))
        {
            const double A = k * UE_TWO_PI / 3.0;
            FVolumePlume F;
            F.RadiusM = 11.0;
            F.LengthM = 420.0 * FMath::Lerp(0.3f, 1.0f, Power);
            F.Spread = 0.012;
            F.Diamonds = 0.25f;
            F.Rough = 0.12f;
            F.Core = FLinearColor(0.80f, 0.90f, 1.0f) * (W * 1.5f);
            F.Outer = FLinearColor(0.22f, 0.34f, 1.0f) * (W * 0.32f);
            // Local +Z toward the nozzle: the ship's +X.
            SetVolumePlume(EnginePlumes[k], PlumeMIDs[k], FVector(EngineExitX, FMath::Sin(A) * EngineRadius, FMath::Cos(A) * EngineRadius),
                FQuat::FindBetweenNormals(FVector::ZAxisVector, FVector::XAxisVector), F);
        }
    }
    if (HotMID) { HotMID->SetVectorParameterValue(TEXT("Glow"), FLinearColor(1.0f, 0.75f, 0.55f) * (W * 1.6f)); }
    if (EngineLight)
    {
        EngineLight->SetVisibility(Power > 0.01f);
        EngineLight->SetRelativeLocation(FVector(EngineExitX - 25.0, 0, 0) * 100.0);
        EngineLight->SetLightColor(FLinearColor(0.62f, 0.76f, 1.0f));
        EngineLight->SetAttenuationRadius(30000.0f);
        EngineLight->SetIntensity(W * 1500.0f);
    }
}
