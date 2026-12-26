// See CLAUDE.md "Interstellar".
#include "AstroStarSkyActor.h"
#include "AstroRenderingSubsystem.h"
#include "AstroSimulationSubsystem.h"
#include "AstroSpaceEnvironment.h"
#include "AstroStarCatalog.h"
#include "Camera/PlayerCameraManager.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "HAL/IConsoleManager.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Math/AstroConstants.h"
#include "ProceduralMeshComponent.h"

static TAutoConsoleVariable<float> CVarAstroStarLimit(
    TEXT("astro.Sky.LimitMagnitude"), 6.8f, TEXT("Faintest naked-eye star (a dark mountain site is ~6.5)."));
static TAutoConsoleVariable<float> CVarAstroStarBrightness(
    TEXT("astro.Sky.StarBrightness"), 1.0f, TEXT("Brightness of the catalogue stars."));
static TAutoConsoleVariable<float> CVarAstroStarSaturation(
    TEXT("astro.Sky.StarColour"), 1.6f, TEXT("Star colour strength: 1 = black body, above = as long exposures show it."));

AAstroStarSkyActor::AAstroStarSkyActor()
{
    Tags.Add(TEXT("AstroSolarSystem")); // hidden in the galaxy scale-domain
    PrimaryActorTick.bCanEverTick = true;
    PrimaryActorTick.TickGroup = TG_PostUpdateWork; // after the camera has moved
    Mesh = CreateDefaultSubobject<UProceduralMeshComponent>(TEXT("Stars"));
    RootComponent = Mesh;
    Mesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    Mesh->SetCastShadow(false);
    Mesh->bNeverDistanceCull = true;
    Mesh->bUseAsyncCooking = true;
    Mesh->SetBoundsScale(1.0e10f); // the shader moves the quads to the sky sphere
    Mesh->SetTranslucentSortPriority(-100); // behind plumes, coronas and atmospheres
}

void AAstroStarSkyActor::BeginPlay()
{
    Super::BeginPlay();
    BuildMesh();
}

void AAstroStarSkyActor::BuildMesh()
{
    const TArray<FAstroCatalogStar>& Stars = FAstroStarCatalog::Get().GetStars();
    UMaterialInterface* Material = LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Rendering/Materials/M_Stars.M_Stars"));
    if (Stars.Num() == 0 || !Material)
    {
        return;
    }
    TArray<FVector> Positions;
    TArray<int32> Triangles;
    TArray<FVector2D> Corners, Props;
    Positions.Reserve(Stars.Num() * 4);
    Corners.Reserve(Stars.Num() * 4);
    Props.Reserve(Stars.Num() * 4);
    Triangles.Reserve(Stars.Num() * 6);
    for (const FAstroCatalogStar& S : Stars)
    {
        const int32 Base = Positions.Num();
        for (const FVector2D& Corner : { FVector2D(-1, -1), FVector2D(1, -1), FVector2D(1, 1), FVector2D(-1, 1) })
        {
            Positions.Add(FVector(S.PositionPc));
            Corners.Add(Corner);
            Props.Add(FVector2D(S.AbsoluteMagnitude, S.TemperatureK / 1000.0));
        }
        Triangles.Append({ Base, Base + 1, Base + 2, Base, Base + 2, Base + 3 });
    }
    Mesh->CreateMeshSection(0, Positions, Triangles, TArray<FVector>(), Corners, Props, TArray<FVector2D>(), TArray<FVector2D>(),
        TArray<FColor>(), TArray<FProcMeshTangent>(), false);
    MID = UMaterialInstanceDynamic::Create(Material, this);
    Mesh->SetMaterial(0, MID);
    bBuilt = true;
}

double AAstroStarSkyActor::GetLimitMagnitude(const UObject* WorldContext)
{
    const UWorld* World = WorldContext ? WorldContext->GetWorld() : nullptr;
    const APlayerController* PC = World ? World->GetFirstPlayerController() : nullptr;
    double Limit = CVarAstroStarLimit.GetValueOnGameThread();
    if (PC && PC->PlayerCameraManager)
    {
        // Each 10x of magnification shows about 3 magnitudes more; the catalogue thins out past 10.
        const double Zoom = FMath::Tan(FMath::DegreesToRadians(35.0)) / FMath::Tan(FMath::DegreesToRadians(0.5 * FMath::Max(PC->PlayerCameraManager->GetFOVAngle(), 0.01f)));
        Limit += 3.0 * FMath::LogX(10.0, FMath::Max(Zoom, 1.0));
    }
    if (const UAstroRenderingSubsystem* Rendering = UAstroRenderingSubsystem::Get(WorldContext); Rendering && Rendering->GetEnvironment())
    {
        Limit -= 14.0 * Rendering->GetEnvironment()->GetDaylight(); // a blue sky hides them all
    }
    return Limit;
}

bool AAstroStarSkyActor::IsLocalStarInSky(const UObject* WorldContext)
{
    const UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(WorldContext);
    return Sim && Sim->IsReady()
        && (Sim->GetSimulation().GetBodyState(Sim->GetRegistry().GetStarIndex()).Position - Sim->GetRenderOrigin()).Length()
            > LocalStarHandoverAU * AstroConstants::AstronomicalUnit;
}

void AAstroStarSkyActor::Tick(float DeltaSeconds)
{
    Super::Tick(DeltaSeconds);
    const UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    const APlayerController* PC = GetWorld()->GetFirstPlayerController();
    const UAstroRenderingSubsystem* Rendering = UAstroRenderingSubsystem::Get(this);
    if (!bBuilt || !Sim || !Sim->IsReady() || !PC || !PC->PlayerCameraManager || !Rendering || !Rendering->GetEnvironment())
    {
        return;
    }
    // The shader works camera-relative; keep the mesh at the camera so its bounds do too.
    SetActorLocation(PC->PlayerCameraManager->GetCameraLocation());

    auto Param = [this](const TCHAR* Name, const FAstroVector3d& V) { MID->SetVectorParameterValue(Name, FLinearColor(V.X, V.Y, V.Z, 0.0f)); };
    auto Axis = [&](const TCHAR* Name, const FAstroVector3d& V)
    {
        const FVector E = Sim->SimToEngineDirection(V);
        MID->SetVectorParameterValue(Name, FLinearColor(E.X, E.Y, E.Z, 0.0f));
    };
    Param(TEXT("ObserverPc"), Sim->GetObserverPc());
    Param(TEXT("Beta"), Sim->GetObserverBeta());
    Axis(TEXT("EclX"), FAstroVector3d(1, 0, 0));
    Axis(TEXT("EclY"), FAstroVector3d(0, 1, 0));
    Axis(TEXT("EclZ"), FAstroVector3d(0, 0, 1));
    const TArray<FAstroCatalogStar>& Stars = FAstroStarCatalog::Get().GetStars();
    const int32 Local = Sim->GetSystem().StarIndex;
    if (Stars.IsValidIndex(Local))
    {
        Param(TEXT("HidePc"), Stars[Local].Position());
    }
    // Close pairs (Alpha Centauri A and B are ~1e-4 pc apart) must not hide each other.
    MID->SetScalarParameterValue(TEXT("HideRadius"), Stars.IsValidIndex(Local) && !IsLocalStarInSky(this) ? 1.0e-5f : 0.0f);
    MID->SetScalarParameterValue(TEXT("LimitMag"), static_cast<float>(GetLimitMagnitude(this)));

    int32 ViewX = 1600, ViewY = 900;
    PC->GetViewportSize(ViewX, ViewY);
    MID->SetScalarParameterValue(TEXT("PixelAngle"), static_cast<float>(2.0 * FMath::Tan(FMath::DegreesToRadians(0.5 * PC->PlayerCameraManager->GetFOVAngle())) / FMath::Max(ViewX, 1)));
    const double White = 1.2 * FMath::Pow(2.0, Rendering->GetEnvironment()->GetExposureEV100());
    MID->SetScalarParameterValue(TEXT("White"), static_cast<float>(White * CVarAstroStarBrightness.GetValueOnGameThread()));
    MID->SetScalarParameterValue(TEXT("Saturation"), CVarAstroStarSaturation.GetValueOnGameThread());
}
