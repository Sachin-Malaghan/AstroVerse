#pragma once
#include "CoreMinimal.h"
#include "Math/AstroVector3d.h"
// The real sky: ~120,000 catalogue stars with 3D positions (HYG / Hipparcos), their names,
// constellation figures as star indices, and the Messier objects. Built by
// Tools/Data/build_sky.py into Content/Sky. Positions are parsecs in the J2000 ecliptic frame
// centred on the Sun - the simulation's axes. See CLAUDE.md "Interstellar".

struct FAstroCatalogStar
{
    FVector3f PositionPc = FVector3f::ZeroVector;
    float AbsoluteMagnitude = 0.0f; // V
    float TemperatureK = 5772.0f;

    FAstroVector3d Position() const { return FAstroVector3d(PositionPc.X, PositionPc.Y, PositionPc.Z); }
};

struct FAstroStarName
{
    FString Name;        // "Sirius" (may be empty)
    FString Designation; // "Alpha CMa", "Gl 551", "HIP 12345"
    FString Constellation;
    FString SpectralType;
    bool bDistanceKnown = true;

    FString Display() const { return Name.IsEmpty() ? Designation : Name; }
};

struct FAstroConstellation
{
    FString Id, Name, Meaning;
    TArray<TArray<int32>> Lines; // star indices
};

struct FAstroMessierObject
{
    FString Id, Name, Kind;
    double Magnitude = 0.0;
    double SizeArcmin = 0.0;
    FAstroVector3d Direction;
};

class ASTROBODIES_API FAstroStarCatalog
{
public:
    // Loaded on first use (~0.3 s). Empty if Content/Sky is missing.
    static const FAstroStarCatalog& Get();

    static constexpr int32 SunIndex = 0;
    static constexpr double MetersPerParsec = 3.0856775814913673e16;
    static constexpr double LightYearsPerParsec = 3.261563777;

    const TArray<FAstroCatalogStar>& GetStars() const { return Stars; }
    const TArray<FAstroConstellation>& GetConstellations() const { return Constellations; }
    const TArray<FAstroMessierObject>& GetMessier() const { return Messier; }
    const FAstroStarName* FindName(int32 Index) const { return Names.Find(Index); }
    FString DisplayName(int32 Index) const;
    // Indices of stars with a proper name, brightest (from the Sun) first.
    const TArray<int32>& GetProperlyNamed() const { return ProperlyNamed; }

    // Apparent V magnitude from a point (pc).
    double ApparentMagnitude(int32 Index, const FAstroVector3d& ObserverPc) const;
    // Bolometric luminosity (solar) from absolute magnitude and temperature; radius by
    // Stefan-Boltzmann; main-sequence mass from luminosity (a rough guide for giants).
    void EstimatePhysical(int32 Index, double& OutLuminosity, double& OutRadius, double& OutMass) const;

    // The star nearest a rest-frame direction, among those brighter than LimitMagnitude, favouring
    // bright ones; INDEX_NONE if none within MaxAngleRad. Beta: the observer's velocity (v / c).
    int32 FindNearDirection(const FAstroVector3d& ApparentDirection, const FAstroVector3d& ObserverPc, const FAstroVector3d& Beta,
                            double MaxAngleRad, double LimitMagnitude) const;

private:
    void Load();

    TArray<FAstroCatalogStar> Stars;
    TMap<int32, FAstroStarName> Names;
    TArray<int32> ProperlyNamed;
    TArray<FAstroConstellation> Constellations;
    TArray<FAstroMessierObject> Messier;
};
