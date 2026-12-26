#pragma once
#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "AstroStarSkyActor.generated.h"
// The catalogue's ~120,000 stars as real points in space (FAstroStarCatalog), drawn from wherever
// the viewer is among them. One static mesh of quads; the material (StarPoint.hlsl) does parallax,
// aberration, Doppler colour and the magnitude limit per vertex, so nothing is updated per star on
// the CPU. Replaces the stars of the photographed sky map. See CLAUDE.md "Interstellar".

class UProceduralMeshComponent;
class UMaterialInstanceDynamic;

UCLASS(NotPlaceable)
class ASTRORENDERING_API AAstroStarSkyActor : public AActor
{
    GENERATED_BODY()

public:
    AAstroStarSkyActor();
    virtual void BeginPlay() override;
    virtual void Tick(float DeltaSeconds) override;

    // Faintest star visible right now: ~6.5 to the eye, deeper through the telescope (light
    // gathered grows with magnification), nothing in a sunlit sky.
    static double GetLimitMagnitude(const UObject* WorldContext);
    // The local star is drawn as a body up close and as a catalogue star beyond this distance.
    static constexpr double LocalStarHandoverAU = 5000.0;
    static bool IsLocalStarInSky(const UObject* WorldContext);

private:
    void BuildMesh();

    UPROPERTY() TObjectPtr<UProceduralMeshComponent> Mesh;
    UPROPERTY() TObjectPtr<UMaterialInstanceDynamic> MID;
    bool bBuilt = false;
};
