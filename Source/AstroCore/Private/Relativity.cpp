// See CLAUDE.md "Interstellar".
#include "Physics/Relativity.h"
#include <cmath>

namespace Relativity
{
    double TripProperSeconds(double Distance, double A)
    {
        // Half the distance: x = c^2/a (cosh(a tau / c) - 1).
        const double Chi = 0.5 * Distance * A / (C * C);
        return 2.0 * C / A * FMath::Loge(1.0 + Chi + FMath::Sqrt(Chi * (Chi + 2.0)));
    }

    double TripCoordinateSeconds(double Distance, double A)
    {
        const double Chi = 0.5 * Distance * A / (C * C);
        return 2.0 * C / A * FMath::Sqrt(Chi * (Chi + 2.0));
    }

    FTripState TripAt(double Distance, double A, double Proper)
    {
        const double Total = TripProperSeconds(Distance, A);
        const double TotalCoordinate = TripCoordinateSeconds(Distance, A);
        Proper = FMath::Clamp(Proper, 0.0, Total);
        const bool bBraking = Proper > 0.5 * Total;
        // Measured from the nearer end, so positions stay exact close to either star.
        const double Rapidity = A * (bBraking ? Total - Proper : Proper) / C;
        const double HalfSinh = std::sinh(0.5 * Rapidity);
        const double Near = C * C / A * 2.0 * HalfSinh * HalfSinh; // cosh - 1, without cancellation
        const double NearTime = C / A * std::sinh(Rapidity);

        FTripState S;
        S.Beta = std::tanh(Rapidity);
        S.Gamma = 1.0 + 2.0 * HalfSinh * HalfSinh;
        S.TravelledMeters = bBraking ? Distance - Near : Near;
        S.RemainingMeters = bBraking ? Near : Distance - Near;
        S.CoordinateSeconds = bBraking ? TotalCoordinate - NearTime : NearTime;
        S.ProperSeconds = Proper;
        return S;
    }

    namespace
    {
        FAstroVector3d Tilt(const FAstroVector3d& Dir, const FAstroVector3d& Beta, double Sign)
        {
            const double B = Beta.Length();
            if (B < 1e-9)
            {
                return Dir;
            }
            const FAstroVector3d N = Beta / B;
            const double Cos0 = Dir.Dot(N);
            const double Cos1 = FMath::Clamp((Cos0 + Sign * B) / (1.0 + Sign * B * Cos0), -1.0, 1.0);
            const FAstroVector3d Perp = Dir - N * Cos0;
            const double P = Perp.Length();
            return P < 1e-12 ? Dir : N * Cos1 + Perp * (FMath::Sqrt(1.0 - Cos1 * Cos1) / P);
        }
    }

    FAstroVector3d Aberrate(const FAstroVector3d& RestDirection, const FAstroVector3d& Beta) { return Tilt(RestDirection, Beta, 1.0); }
    FAstroVector3d Deaberrate(const FAstroVector3d& ApparentDirection, const FAstroVector3d& Beta) { return Tilt(ApparentDirection, Beta, -1.0); }

    double DopplerFactor(const FAstroVector3d& RestDirection, const FAstroVector3d& Beta)
    {
        const double B2 = FMath::Min(Beta.LengthSquared(), 1.0 - 1e-15);
        return (1.0 + RestDirection.Dot(Beta)) / FMath::Sqrt(1.0 - B2);
    }

    double DopplerMagnitudeShift(double TemperatureK, double Doppler)
    {
        // I/nu^3 is invariant, so a black body at T is seen as one at T D; the source's solid angle
        // shrinks by D^2 ahead. hc / (k * 550 nm) = 26160 K.
        const double X = 26160.0;
        auto Planck = [X](double T) { return 1.0 / (FMath::Exp(FMath::Min(X / T, 300.0)) - 1.0); };
        const double Ratio = Planck(TemperatureK * Doppler) / Planck(TemperatureK) / (Doppler * Doppler);
        return -2.5 * FMath::LogX(10.0, FMath::Max(Ratio, 1e-100));
    }
}
