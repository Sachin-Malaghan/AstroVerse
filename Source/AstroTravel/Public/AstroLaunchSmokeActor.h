#pragma once
#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "Math/AstroVector3d.h"
#include "AstroLaunchSmokeActor.generated.h"
// Launch smoke and steam: the cloud that rolls out from the pad at ignition and the trail behind
// solid and kerosene engines (hydrogen burns clean). Puffs live in Earth's body-fixed frame, so the
// trail stays in the air where it was made while the rocket climbs away. Instanced camera-facing
// quads, sorted back to front; Smoke.hlsl does the look. See CLAUDE.md "Missions".

class UInstancedStaticMeshComponent;
class UMaterialInstanceDynamic;

UCLASS(NotPlaceable)
class ASTROTRAVEL_API AAstroLaunchSmokeActor : public AActor
{
    GENERATED_BODY()

public:
    AAstroLaunchSmokeActor();
    virtual void BeginPlay() override;

    // Body-fixed site frame (m), for the ground cloud.
    void SetSite(const FAstroVector3d& PadBase, const FAstroVector3d& Up, const FAstroVector3d& East, const FAstroVector3d& North);

    // The deluge and exhaust cloud at the pad, 0..1.
    void EmitGround(float DeltaSeconds, float Power);
    // The trail: Nozzle and Exhaust velocity direction (body-fixed), Sootiness 0 (steam) .. 1.
    void EmitTrail(const FAstroVector3d& Nozzle, const FAstroVector3d& Backward, double SizeM, double Altitude, float Whiteness);
    // Forgets the last nozzle position, so the next trail doesn't connect to it.
    void BreakTrail() { bHasLast = false; }

    // Ages the puffs and draws them. ToEngine maps body-fixed metres to engine space.
    void UpdatePuffs(float DeltaSeconds, TFunctionRef<FVector(const FAstroVector3d&)> ToEngine, const FVector& Camera, const FRotator& View,
        const FVector& ToSun, double SunLux, double SkyNits, double White);

private:
    struct FPuff
    {
        FAstroVector3d Position, Velocity;
        double Size = 10.0, EndSize = 40.0;
        float Age = 0.0f, Life = 10.0f, Seed = 0.0f, Heat = 0.0f, Whiteness = 1.0f, Opacity = 0.8f;
        bool bGround = false;
    };
    void Add(const FPuff& Puff);

    UPROPERTY() TObjectPtr<UInstancedStaticMeshComponent> Quads;
    UPROPERTY() TObjectPtr<UMaterialInstanceDynamic> MID;
    TArray<FPuff> Puffs;
    TArray<TPair<double, int32>> Order;
    FRandomStream Random;
    FAstroVector3d Pad, Up, East, North, Last;
    bool bHasLast = false;
    double GroundDebt = 0.0;
    int32 DrawnLast = 0;
};
