#pragma once
#include "CoreMinimal.h"
#include "Engine/DataTable.h"
#include "Math/AstroVector3d.h"
#include "AstroStarSystems.generated.h"
// Other stars as places to go. A system is a row of DT_StarSystems with its confirmed planets in
// DT_Exoplanets (NASA Exoplanet Archive), or any catalogue star on its own. Each is turned into
// ordinary body rows, so the registry, N-body simulation, orbiting, landing and HUD all work there
// unchanged; UAstroSimulationSubsystem::LoadStarSystem swaps it in. One system is simulated at a
// time - stars never become N-body particles of a galaxy (fidelity rule). See CLAUDE.md
// "Interstellar".

class FBodyRegistry;

USTRUCT(BlueprintType)
struct ASTROBODIES_API FAstroStarSystemRow : public FTableRowBase
{
    GENERATED_BODY()

    UPROPERTY(EditAnywhere, Category = "Star") FString DisplayName;
    // Index into the star catalogue (Content/Sky/stars.bin).
    UPROPERTY(EditAnywhere, Category = "Star") int32 StarIndex = -1;
    // Heliocentric, J2000 ecliptic, parsecs.
    UPROPERTY(EditAnywhere, Category = "Star") double XPc = 0.0;
    UPROPERTY(EditAnywhere, Category = "Star") double YPc = 0.0;
    UPROPERTY(EditAnywhere, Category = "Star") double ZPc = 0.0;
    UPROPERTY(EditAnywhere, Category = "Star") double TemperatureK = 5772.0;
    UPROPERTY(EditAnywhere, Category = "Star") double RadiusSun = 1.0;
    UPROPERTY(EditAnywhere, Category = "Star") double MassSun = 1.0;
    UPROPERTY(EditAnywhere, Category = "Star") double LuminositySun = 1.0;
    UPROPERTY(EditAnywhere, Category = "Star") FString SpectralType;
    UPROPERTY(EditAnywhere, Category = "Star") bool bFeatured = false;
    UPROPERTY(EditAnywhere, Category = "Star") FString Summary;
    UPROPERTY(EditAnywhere, Category = "Star") FString Notes;
};

USTRUCT(BlueprintType)
struct ASTROBODIES_API FAstroExoplanetRow : public FTableRowBase
{
    GENERATED_BODY()

    UPROPERTY(EditAnywhere, Category = "Planet") FName System;
    UPROPERTY(EditAnywhere, Category = "Planet") FString DisplayName;
    UPROPERTY(EditAnywhere, Category = "Planet") double GMKm3PerS2 = 398600.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double RadiusKm = 6371.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double SemiMajorAxisAU = 1.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double Eccentricity = 0.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double InclinationDeg = 0.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double LongAscendingNodeDeg = 0.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double LongPeriapsisDeg = 0.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double MeanLongitudeDeg = 0.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double PoleRADeg = 0.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double PoleDecDeg = 90.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double RotationRateDegPerDay = 360.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double PeriodDays = 365.25;
    UPROPERTY(EditAnywhere, Category = "Planet") double EquilibriumTemperatureK = 255.0;
    UPROPERTY(EditAnywhere, Category = "Planet") double InsolationEarth = 1.0;
    // Rows of DT_Appearance / DT_Terrain used for the look and relief (ExoTemperate, ExoLava, ...).
    UPROPERTY(EditAnywhere, Category = "Planet") FName AppearanceClass;
    UPROPERTY(EditAnywhere, Category = "Planet") bool bTidallyLocked = false;
    UPROPERTY(EditAnywhere, Category = "Planet") int32 DiscoveryYear = 0;
    UPROPERTY(EditAnywhere, Category = "Planet") FString DiscoveryMethod;
    UPROPERTY(EditAnywhere, Category = "Planet") FString Notes;
};

struct FAstroStarSystemInfo
{
    FName SystemID;
    FString DisplayName;
    int32 StarIndex = INDEX_NONE;
    FAstroVector3d PositionPc;
    double TemperatureK = 5772.0;
    double RadiusSun = 1.0;
    double MassSun = 1.0;
    double LuminositySun = 1.0;
    FString SpectralType;
    FString Summary;
    bool bFeatured = false;
    bool bMeasured = true; // false: size and mass estimated from brightness and colour
    int32 PlanetCount = 0;
};

struct ASTROBODIES_API FAstroStarSystems
{
    static FName Home() { return TEXT("Sol"); }
    // A row of DT_StarSystems, "Sol", "Star<catalogue index>", or a star's proper name without spaces.
    static bool Resolve(FName SystemID, FAstroStarSystemInfo& Out);
    // The system for a catalogue star: its table row if it has one, else "Star<index>".
    static FName IdForStar(int32 StarIndex);
    // Table systems (planets known), nearest to the given point first.
    static TArray<FName> List(const FAstroVector3d& FromPc, bool bFeaturedOnly);
    static const FAstroExoplanetRow* FindPlanet(FName BodyID);
    // The planet an arriving ship makes for: temperate if there is one, else the largest look at the
    // star's family; None for a star with no known planets.
    static FName ArrivalPlanet(FName SystemID);

    // Fills Registry with the system's star and planets (not for Sol).
    static bool BuildRegistry(const FAstroStarSystemInfo& Info, FBodyRegistry& Registry, FString& OutError);
};
