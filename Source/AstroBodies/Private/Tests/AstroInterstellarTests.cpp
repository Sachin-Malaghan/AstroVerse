// Interstellar validation: trip physics against a direct numerical integration, the sky against
// published values, and every exoplanet system against its measured periods. See CLAUDE.md "Interstellar".
#include "Misc/AutomationTest.h"
#include "AstroStarCatalog.h"
#include "AstroStarSystems.h"
#include "BodyRegistry.h"
#include "SolarSystemSimulation.h"
#include "Math/AstroConstants.h"
#include "Physics/Relativity.h"
#include <cmath>

#if WITH_DEV_AUTOMATION_TESTS

namespace AstroInterstellarTests
{
    constexpr EAutomationTestFlags Flags = EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter;
    constexpr double Ly = FAstroStarCatalog::MetersPerParsec / FAstroStarCatalog::LightYearsPerParsec;
    constexpr double Year = AstroConstants::SecondsPerJulianYear;

    int32 Star(const TCHAR* Name)
    {
        for (int32 i : FAstroStarCatalog::Get().GetProperlyNamed())
        {
            if (FAstroStarCatalog::Get().FindName(i)->Name == Name) { return i; }
        }
        return INDEX_NONE;
    }

    double SeparationDeg(const TCHAR* A, const TCHAR* B)
    {
        const TArray<FAstroCatalogStar>& S = FAstroStarCatalog::Get().GetStars();
        const int32 I = Star(A), J = Star(B);
        return I == INDEX_NONE || J == INDEX_NONE ? -1.0
            : FMath::RadiansToDegrees(FMath::Acos(S[I].Position().Normalized().Dot(S[J].Position().Normalized())));
    }
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAstroRelativisticTripTest, "AstroVerse.Interstellar.RelativisticTrip", AstroInterstellarTests::Flags)
bool FAstroRelativisticTripTest::RunTest(const FString&)
{
    using namespace AstroInterstellarTests;
    const double A = 9.80665;
    for (double Light : { 4.2465, 40.66, 500.0 })
    {
        const double D = Light * Ly;
        // Integrate dv/dt = a / gamma^3, dtau = dt / gamma to the midpoint, in small steps of proper time.
        const double Total = Relativity::TripProperSeconds(D, A);
        const int32 N = 400000;
        const double H = 0.5 * Total / N;
        double U = 0.0, X = 0.0, T = 0.0; // U = gamma beta
        for (int32 i = 0; i < N; ++i)
        {
            const double Um = U + 0.5 * H * A / Relativity::C * std::sqrt(1.0 + U * U);
            const double G = std::sqrt(1.0 + Um * Um);
            U += H * A / Relativity::C * G;
            X += H * Um * Relativity::C;
            T += H * G;
        }
        TestTrue(FString::Printf(TEXT("%.1f ly: distance covered by the midpoint"), Light), FMath::Abs(X / (0.5 * D) - 1.0) < 1e-5);
        TestTrue(FString::Printf(TEXT("%.1f ly: Earth time"), Light), FMath::Abs(2.0 * T / Relativity::TripCoordinateSeconds(D, A) - 1.0) < 1e-5);
        const Relativity::FTripState Mid = Relativity::TripAt(D, A, 0.5 * Total);
        TestTrue(FString::Printf(TEXT("%.1f ly: top gamma"), Light), FMath::Abs(std::sqrt(1.0 + U * U) / Mid.Gamma - 1.0) < 1e-5);
        // Continuous across the midpoint, and at rest at both ends.
        const Relativity::FTripState After = Relativity::TripAt(D, A, 0.5 * Total + 1.0);
        TestTrue(TEXT("Continuous at the flip"), FMath::Abs(After.TravelledMeters - Mid.TravelledMeters - Mid.Beta * Mid.Gamma * Relativity::C) < 1.0e-6 * D);
        const Relativity::FTripState End = Relativity::TripAt(D, A, Total);
        TestTrue(TEXT("Stops at the destination"), End.Beta < 1e-9 && End.RemainingMeters < 1.0);
    }
    const double D = 4.2465 * Ly;
    TestTrue(TEXT("Proxima: 3.5 years on board"), FMath::Abs(Relativity::TripProperSeconds(D, A) / Year - 3.54) < 0.01);
    TestTrue(TEXT("Proxima: 5.9 years on Earth"), FMath::Abs(Relativity::TripCoordinateSeconds(D, A) / Year - 5.87) < 0.01);
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAstroAberrationTest, "AstroVerse.Interstellar.Aberration", AstroInterstellarTests::Flags)
bool FAstroAberrationTest::RunTest(const FString&)
{
    const FAstroVector3d Beta(0.9, 0.0, 0.0);
    // A star abeam in the rest frame is seen at cos(theta') = beta.
    TestTrue(TEXT("Abeam star moves forward to acos(beta)"), FMath::Abs(Relativity::Aberrate(FAstroVector3d(0, 1, 0), Beta).X - 0.9) < 1e-12);
    TestTrue(TEXT("Dead ahead: D = sqrt((1+b)/(1-b))"), FMath::Abs(Relativity::DopplerFactor(FAstroVector3d(1, 0, 0), Beta) - std::sqrt(1.9 / 0.1)) < 1e-9);
    TestTrue(TEXT("Dead astern is the inverse"), FMath::Abs(Relativity::DopplerFactor(FAstroVector3d(-1, 0, 0), Beta) - std::sqrt(0.1 / 1.9)) < 1e-9);
    const FAstroVector3d Dir = FAstroVector3d(-0.3, 0.5, 0.81).Normalized();
    const FAstroVector3d Tilted(0.4, -0.6, 0.5);
    TestTrue(TEXT("Round trip"), (Relativity::Deaberrate(Relativity::Aberrate(Dir, Tilted), Tilted) - Dir).Length() < 1e-12);
    TestTrue(TEXT("At rest nothing changes"), FMath::Abs(Relativity::DopplerMagnitudeShift(5800.0, 1.0)) < 1e-12);
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAstroStarCatalogTest, "AstroVerse.Interstellar.StarCatalogue", AstroInterstellarTests::Flags)
bool FAstroStarCatalogTest::RunTest(const FString&)
{
    using namespace AstroInterstellarTests;
    const FAstroStarCatalog& Sky = FAstroStarCatalog::Get();
    if (!TestTrue(TEXT("Catalogue loads"), Sky.GetStars().Num() > 119000))
    {
        return false;
    }
    // Published separations (deg).
    TestTrue(TEXT("Dubhe - Merak 5.4 deg"), FMath::Abs(SeparationDeg(TEXT("Dubhe"), TEXT("Merak")) - 5.37) < 0.03);
    TestTrue(TEXT("Betelgeuse - Rigel 18.6 deg"), FMath::Abs(SeparationDeg(TEXT("Betelgeuse"), TEXT("Rigel")) - 18.6) < 0.1);
    TestTrue(TEXT("Castor - Pollux 4.5 deg"), FMath::Abs(SeparationDeg(TEXT("Castor"), TEXT("Pollux")) - 4.51) < 0.05);
    // Ecliptic frame: Regulus lies half a degree from the ecliptic; Polaris at ecliptic latitude 66.1.
    TestTrue(TEXT("Regulus ecliptic latitude"), FMath::Abs(FMath::RadiansToDegrees(FMath::Asin(Sky.GetStars()[Star(TEXT("Regulus"))].Position().Normalized().Z)) - 0.46) < 0.05);
    TestTrue(TEXT("Polaris ecliptic latitude"), FMath::Abs(FMath::RadiansToDegrees(FMath::Asin(Sky.GetStars()[Star(TEXT("Polaris"))].Position().Normalized().Z)) - 66.1) < 0.1);
    TestTrue(TEXT("Sirius magnitude"), FMath::Abs(Sky.ApparentMagnitude(Star(TEXT("Sirius")), FAstroVector3d()) + 1.44) < 0.02);
    // The Sun from Alpha Centauri: a magnitude 0.4 star, in Cassiopeia.
    const FAstroVector3d Alpha = Sky.GetStars()[Star(TEXT("Rigil Kentaurus"))].Position();
    TestTrue(TEXT("Sun from Alpha Centauri"), FMath::Abs(Sky.ApparentMagnitude(FAstroStarCatalog::SunIndex, Alpha) - 0.45) < 0.1);
    const FAstroVector3d SunSeen = (Alpha * -1.0).Normalized();
    const FAstroVector3d Segin = (Sky.GetStars()[Star(TEXT("Segin"))].Position() - Alpha).Normalized();
    TestTrue(TEXT("...beside epsilon Cassiopeiae"), FMath::RadiansToDegrees(FMath::Acos(SunSeen.Dot(Segin))) < 8.0);
    TestEqual(TEXT("Constellations"), Sky.GetConstellations().Num(), 89);
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAstroStarSystemsTest, "AstroVerse.Interstellar.ExoplanetSystems", AstroInterstellarTests::Flags)
bool FAstroStarSystemsTest::RunTest(const FString&)
{
    const TArray<FName> All = FAstroStarSystems::List(FAstroVector3d(), false);
    TestTrue(TEXT("Home first, then Proxima"), All.Num() == 120 && All[0] == FAstroStarSystems::Home() && All[1] == TEXT("ProximaCen"));
    int32 Planets = 0, Mismatched = 0;
    for (FName ID : All)
    {
        FAstroStarSystemInfo Info;
        FBodyRegistry Registry;
        FString Error;
        if (ID == FAstroStarSystems::Home()) { continue; }
        if (!TestTrue(ID.ToString() + TEXT(" builds"), FAstroStarSystems::Resolve(ID, Info) && FAstroStarSystems::BuildRegistry(Info, Registry, Error)))
        {
            AddError(Error);
            continue;
        }
        for (int32 i = 0; i < Registry.Num(); ++i)
        {
            const FAstroExoplanetRow* Row = FAstroStarSystems::FindPlanet(Registry.Get(i).BodyID);
            if (Row)
            {
                ++Planets;
                // The orbit we fly (from the tabulated axis and masses) against the measured period.
                const double Days = KeplerOrbit::OrbitalPeriod(Registry.Get(i).Elements, Registry.GetOrbitMu(i)) / AstroConstants::SecondsPerDay;
                if (FMath::Abs(Days / Row->PeriodDays - 1.0) > 0.12)
                {
                    ++Mismatched;
                    AddInfo(FString::Printf(TEXT("%s: %.2f d from the axis, %.2f d measured"), *Registry.Get(i).BodyID.ToString(), Days, Row->PeriodDays));
                }
            }
        }
    }
    TestEqual(TEXT("Planets"), Planets, 217);
    // The archive mixes solutions from different papers, so a few axes and periods disagree.
    TestTrue(FString::Printf(TEXT("Periods agree (%d of %d off by more than 12%%)"), Mismatched, Planets), Mismatched <= 12);

    // TRAPPIST-1's tightly packed seven stay put under full mutual gravity for 60 days.
    FAstroStarSystemInfo Info;
    FBodyRegistry Registry;
    FString Error;
    FAstroStarSystems::Resolve(TEXT("TRAPPIST1"), Info);
    FAstroStarSystems::BuildRegistry(Info, Registry, Error);
    FSolarSystemSimulation Sim;
    const double Start = 30.0 * AstroConstants::SecondsPerJulianYear;
    Sim.Initialize(Registry, Start, 600.0, true);
    Sim.SetMaxStepsPerAdvance(1000000);
    for (int32 Day = 1; Day <= 60; Day += 7)
    {
        Sim.AdvanceTo(Start + Day * AstroConstants::SecondsPerDay);
        for (int32 i = 0; i < Registry.Num(); ++i)
        {
            if (Registry.Get(i).BodyType == EAstroBodyType::Planet)
            {
                const double R = (Sim.GetBodyState(i).Position - Sim.GetBodyState(Registry.GetStarIndex()).Position).Length() / Registry.Get(i).Elements.SemiMajorAxis;
                if (FMath::Abs(R - 1.0) > 0.05) { AddError(FString::Printf(TEXT("%s drifted to %.3f of its orbit on day %d"), *Registry.Get(i).BodyID.ToString(), R, Day)); }
            }
        }
    }
    return true;
}

#endif
