#pragma once
#include "CoreMinimal.h"
#include "Math/AstroVector3d.h"
// Special relativity for interstellar flight: a "flip and burn" trip at constant proper
// acceleration, and what the sky looks like from a fast ship (aberration, Doppler shift).
// Engine-agnostic and unit-tested. The star shader (StarPoint.hlsl) uses the same formulas.
// See CLAUDE.md "Interstellar".

namespace Relativity
{
    inline constexpr double C = 299792458.0; // m/s

    // State part-way through a trip of a given length, accelerating to the midpoint, then braking.
    struct ASTROCORE_API FTripState
    {
        double Beta = 0.0;           // v / c
        double Gamma = 1.0;
        double TravelledMeters = 0.0;
        double RemainingMeters = 0.0;
        double CoordinateSeconds = 0.0; // elapsed on Earth's clocks
        double ProperSeconds = 0.0;     // elapsed on board
    };

    // Total time on board / on Earth for DistanceMeters at constant proper acceleration (m/s^2).
    ASTROCORE_API double TripProperSeconds(double DistanceMeters, double Acceleration);
    ASTROCORE_API double TripCoordinateSeconds(double DistanceMeters, double Acceleration);
    // Where the ship is after ProperSeconds on board (clamped to the trip).
    ASTROCORE_API FTripState TripAt(double DistanceMeters, double Acceleration, double ProperSeconds);

    // Apparent unit direction of a light source for an observer moving at Beta (vector, v / c),
    // given its unit direction in the rest frame: stars crowd toward the direction of motion.
    ASTROCORE_API FAstroVector3d Aberrate(const FAstroVector3d& RestDirection, const FAstroVector3d& Beta);
    // Inverse of Aberrate.
    ASTROCORE_API FAstroVector3d Deaberrate(const FAstroVector3d& ApparentDirection, const FAstroVector3d& Beta);
    // Received / emitted frequency for a source in the rest-frame direction (> 1: blueshift).
    ASTROCORE_API double DopplerFactor(const FAstroVector3d& RestDirection, const FAstroVector3d& Beta);
    // Change in V magnitude of a black-body star of TemperatureK seen with this Doppler factor.
    ASTROCORE_API double DopplerMagnitudeShift(double TemperatureK, double Doppler);
}
