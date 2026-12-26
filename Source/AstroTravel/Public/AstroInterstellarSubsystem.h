#pragma once
#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "AstroStarSystems.h"
#include "Math/AstroVector3d.h"
#include "Physics/Relativity.h"
#include "AstroInterstellarSubsystem.generated.h"
// Flight to another star under real special relativity (user decision 2026-12-26): constant 1 g
// acceleration to the midpoint, then 1 g slowing, nose first throughout. The trip is played in about a minute, with the
// clock rate ramped so departure and arrival happen at watchable speed. The simulation's origin
// rides the path; at the midpoint - when no body of either system can be seen - the destination's
// system is loaded in place of the old one (UAstroSimulationSubsystem::LoadStarSystem) and the
// simulated date jumps to the arrival date on Earth's calendar. The sky (aberration, Doppler) is
// drawn from the observer velocity set here. The mission director puts the ship in the picture.
// See CLAUDE.md "Interstellar".

DECLARE_MULTICAST_DELEGATE_OneParam(FOnAstroInterstellarArrived, FName /*BodyID to orbit*/);
DECLARE_MULTICAST_DELEGATE(FOnAstroInterstellarPathApplied);

UCLASS()
class ASTROTRAVEL_API UAstroInterstellarSubsystem : public UTickableWorldSubsystem
{
    GENERATED_BODY()

public:
    virtual bool ShouldCreateSubsystem(UObject* Outer) const override;
    virtual void Tick(float DeltaTime) override;
    virtual TStatId GetStatId() const override;
    static UAstroInterstellarSubsystem* Get(const UObject* WorldContext);

    // Leaves the current system for another star (see FAstroStarSystems::Resolve).
    bool Begin(FName SystemID);
    void Cancel();
    // Jumps to the arrival.
    void FinishNow();

    bool IsFlying() const { return bFlying; }
    const FAstroStarSystemInfo& GetTarget() const { return Target; }
    const Relativity::FTripState& GetState() const { return State; }
    double GetTotalProperSeconds() const { return TotalProper; }
    double GetTotalCoordinateSeconds() const { return TotalCoordinate; }
    double GetDistanceMeters() const { return Distance; }
    double GetProgress() const { return Duration > 0.0 ? FMath::Clamp(ScreenTime / Duration, 0.0, 1.0) : 0.0; }
    // Past the midpoint: speed is coming down. The ship flies nose first throughout.
    bool IsSlowing() const;
    // Main engine power 0..1 (first half only).
    double GetEnginePower() const;
    // Flight direction, sim axes.
    const FAstroVector3d& GetHeading() const { return Heading; }
    // On-board seconds passing per real second right now.
    double GetPlaybackRate() const { return PlaybackRate; }

    // The user's look (deg) around the default view, and throttle (-1..1, trims the playback pace).
    void AddLook(const FVector2D& Delta);
    void SetThrottle(float Throttle) { Pace = FMath::Clamp(1.0 + 1.5 * Throttle, 0.3, 3.0); }

    // Trip estimate from here, for the destination picker.
    static void Estimate(const UObject* WorldContext, const FAstroStarSystemInfo& To, double& OutLightYears, double& OutCrewYears, double& OutEarthYears);

    FOnAstroInterstellarPathApplied OnPathApplied;
    FOnAstroInterstellarArrived OnArrived;

    static constexpr double Acceleration = 9.80665; // m/s^2: comfortable 1 g

private:
    void BuildClock();
    double ProperAt(double Seconds) const;
    void EnterTargetSystem();
    void Apply();
    void Arrive();

    bool bFlying = false;
    bool bInTarget = false;
    FAstroStarSystemInfo Target;
    FName ArrivalBody;
    FAstroVector3d Heading;       // unit, sim axes
    FAstroVector3d StartLocal;    // departure point, old system's frame (m)
    FAstroVector3d EndLocal;      // arrival point, new system's frame (m)
    double Distance = 0.0;
    double TotalProper = 0.0, TotalCoordinate = 0.0;
    double DepartureSim = 0.0;
    double ScreenTime = 0.0, Duration = 0.0, Pace = 1.0, PlaybackRate = 0.0;
    TArray<double> Clock;         // on-board seconds at evenly spaced screen times
    Relativity::FTripState State;
    FQuat StartRotation = FQuat::Identity;
    FVector2D LookOffset = FVector2D::ZeroVector;
    double SinceLook = 100.0;
};
