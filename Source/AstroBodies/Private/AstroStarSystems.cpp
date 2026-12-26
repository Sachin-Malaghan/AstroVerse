// See CLAUDE.md "Interstellar".
#include "AstroStarSystems.h"
#include "AstroBodiesSettings.h"
#include "AstroStarCatalog.h"
#include "BodyRegistry.h"
#include "Misc/Paths.h"

namespace
{
    constexpr double SunGMKm = 132712440018.0, SunRadiusKm = 695700.0, SunLuminosityW = 3.828e26;

    const UDataTable* Systems()
    {
        return LoadObject<UDataTable>(nullptr, TEXT("/Game/Bodies/DataTables/DT_StarSystems.DT_StarSystems"));
    }

    const UDataTable* Planets()
    {
        return LoadObject<UDataTable>(nullptr, TEXT("/Game/Bodies/DataTables/DT_Exoplanets.DT_Exoplanets"));
    }

    void ForEachPlanet(FName System, TFunctionRef<void(FName, const FAstroExoplanetRow&)> Visit)
    {
        if (const UDataTable* Table = Planets())
        {
            Table->ForeachRow<FAstroExoplanetRow>(TEXT("AstroStarSystems"), [&](const FName& Name, const FAstroExoplanetRow& Row)
            {
                if (Row.System == System) { Visit(Name, Row); }
            });
        }
    }

    FAstroStarSystemInfo FromRow(FName ID, const FAstroStarSystemRow& Row)
    {
        FAstroStarSystemInfo I;
        I.SystemID = ID;
        I.DisplayName = Row.DisplayName;
        I.StarIndex = Row.StarIndex;
        I.PositionPc = FAstroVector3d(Row.XPc, Row.YPc, Row.ZPc);
        I.TemperatureK = Row.TemperatureK;
        I.RadiusSun = Row.RadiusSun;
        I.MassSun = Row.MassSun;
        I.LuminositySun = Row.LuminositySun;
        I.SpectralType = Row.SpectralType;
        I.Summary = Row.Summary;
        I.bFeatured = Row.bFeatured;
        ForEachPlanet(ID, [&I](FName, const FAstroExoplanetRow&) { ++I.PlanetCount; });
        return I;
    }
}

bool FAstroStarSystems::Resolve(FName SystemID, FAstroStarSystemInfo& Out)
{
    if (SystemID.IsNone())
    {
        return false;
    }
    if (SystemID == Home())
    {
        Out = FAstroStarSystemInfo();
        Out.SystemID = Home();
        Out.DisplayName = TEXT("Solar System");
        Out.StarIndex = FAstroStarCatalog::SunIndex;
        Out.SpectralType = TEXT("G2V");
        Out.PlanetCount = 8;
        Out.bFeatured = true;
        Out.Summary = TEXT("Home.");
        return true;
    }
    const UDataTable* Table = Systems();
    if (const FAstroStarSystemRow* Row = Table ? Table->FindRow<FAstroStarSystemRow>(SystemID, TEXT("AstroStarSystems"), false) : nullptr)
    {
        Out = FromRow(SystemID, *Row);
        return true;
    }

    // Any catalogue star, by index or by proper name.
    const FAstroStarCatalog& Catalog = FAstroStarCatalog::Get();
    const FString ID = SystemID.ToString();
    int32 Index = INDEX_NONE;
    if (ID.StartsWith(TEXT("Star")) && ID.Mid(4).IsNumeric())
    {
        Index = FCString::Atoi(*ID.Mid(4));
    }
    else
    {
        for (int32 Named : Catalog.GetProperlyNamed())
        {
            if (Catalog.FindName(Named)->Name.Replace(TEXT(" "), TEXT("")).Equals(ID, ESearchCase::IgnoreCase))
            {
                Index = Named;
                break;
            }
        }
        if (Index != INDEX_NONE && IdForStar(Index) != FName(*FString::Printf(TEXT("Star%d"), Index)))
        {
            return Resolve(IdForStar(Index), Out);
        }
    }
    if (!Catalog.GetStars().IsValidIndex(Index) || Index == FAstroStarCatalog::SunIndex)
    {
        return false;
    }
    Out = FAstroStarSystemInfo();
    Out.SystemID = FName(*FString::Printf(TEXT("Star%d"), Index));
    Out.DisplayName = Catalog.DisplayName(Index);
    Out.StarIndex = Index;
    Out.PositionPc = Catalog.GetStars()[Index].Position();
    Out.TemperatureK = Catalog.GetStars()[Index].TemperatureK;
    Out.bMeasured = false;
    Catalog.EstimatePhysical(Index, Out.LuminositySun, Out.RadiusSun, Out.MassSun);
    if (const FAstroStarName* Name = Catalog.FindName(Index))
    {
        Out.SpectralType = Name->SpectralType;
    }
    return true;
}

FName FAstroStarSystems::IdForStar(int32 StarIndex)
{
    if (StarIndex == FAstroStarCatalog::SunIndex)
    {
        return Home();
    }
    FName Found;
    if (const UDataTable* Table = Systems())
    {
        Table->ForeachRow<FAstroStarSystemRow>(TEXT("AstroStarSystems"), [&](const FName& Name, const FAstroStarSystemRow& Row)
        {
            if (Row.StarIndex == StarIndex) { Found = Name; }
        });
    }
    return Found.IsNone() ? FName(*FString::Printf(TEXT("Star%d"), StarIndex)) : Found;
}

TArray<FName> FAstroStarSystems::List(const FAstroVector3d& FromPc, bool bFeaturedOnly)
{
    TArray<TPair<double, FName>> Found;
    Found.Emplace(FromPc.Length(), Home());
    if (const UDataTable* Table = Systems())
    {
        Table->ForeachRow<FAstroStarSystemRow>(TEXT("AstroStarSystems"), [&](const FName& Name, const FAstroStarSystemRow& Row)
        {
            if (Row.bFeatured || !bFeaturedOnly)
            {
                Found.Emplace((FAstroVector3d(Row.XPc, Row.YPc, Row.ZPc) - FromPc).Length(), Name);
            }
        });
    }
    Found.Sort([](const TPair<double, FName>& A, const TPair<double, FName>& B) { return A.Key < B.Key; });
    TArray<FName> Out;
    for (const TPair<double, FName>& P : Found) { Out.Add(P.Value); }
    return Out;
}

const FAstroExoplanetRow* FAstroStarSystems::FindPlanet(FName BodyID)
{
    const UDataTable* Table = Planets();
    return Table ? Table->FindRow<FAstroExoplanetRow>(BodyID, TEXT("AstroStarSystems"), false) : nullptr;
}

FName FAstroStarSystems::ArrivalPlanet(FName SystemID)
{
    if (SystemID == Home())
    {
        return TEXT("Earth");
    }
    FName Best;
    double BestScore = -1.0;
    ForEachPlanet(SystemID, [&](FName Name, const FAstroExoplanetRow& Row)
    {
        // Closest to Earth's insolation among small worlds, then whatever is biggest.
        const double Likeness = Row.AppearanceClass == TEXT("ExoTemperate") ? 100.0 - 20.0 * FMath::Abs(FMath::Loge(FMath::Max(Row.InsolationEarth, 1e-3) / 0.8)) : 0.0;
        const double Score = FMath::Max(Likeness, 0.0) + Row.RadiusKm * 1e-5;
        if (Score > BestScore)
        {
            BestScore = Score;
            Best = Name;
        }
    });
    return Best;
}

bool FAstroStarSystems::BuildRegistry(const FAstroStarSystemInfo& Info, FBodyRegistry& Registry, FString& OutError)
{
    UDataTable* Table = NewObject<UDataTable>(GetTransientPackage());
    Table->RowStruct = FAstroBodyDataRow::StaticStruct();

    FAstroBodyDataRow Star;
    Star.DisplayName = FText::FromString(Info.DisplayName);
    Star.BodyType = EAstroBodyType::Star;
    Star.GMKm3PerS2 = Info.MassSun * SunGMKm;
    Star.EquatorialRadiusKm = Info.RadiusSun * SunRadiusKm;
    Star.LuminosityWatts = Info.LuminositySun * SunLuminosityW;
    Star.RotationRateDegPerDay = 10.0;
    Star.Notes = Info.bMeasured ? TEXT("NASA Exoplanet Archive.") : TEXT("Radius, mass and luminosity estimated from HYG magnitude and colour.");
    Table->AddRow(Info.SystemID, Star);

    ForEachPlanet(Info.SystemID, [&](FName Name, const FAstroExoplanetRow& P)
    {
        FAstroBodyDataRow Row;
        Row.DisplayName = FText::FromString(P.DisplayName);
        Row.BodyType = EAstroBodyType::Planet;
        Row.ParentID = Info.SystemID;
        Row.GMKm3PerS2 = P.GMKm3PerS2;
        Row.EquatorialRadiusKm = P.RadiusKm;
        Row.SemiMajorAxisAU = P.SemiMajorAxisAU;
        Row.Eccentricity = P.Eccentricity;
        Row.InclinationDeg = P.InclinationDeg;
        Row.LongAscendingNodeDeg = P.LongAscendingNodeDeg;
        Row.LongPeriapsisDeg = P.LongPeriapsisDeg;
        Row.MeanLongitudeDeg = P.MeanLongitudeDeg;
        Row.PoleRADeg = P.PoleRADeg;
        Row.PoleDecDeg = P.PoleDecDeg;
        Row.RotationRateDegPerDay = P.RotationRateDegPerDay;
        Row.Notes = P.Notes;
        Table->AddRow(Name, Row);
    });
    if (!Registry.LoadFromDataTables(Table, nullptr, OutError))
    {
        return false;
    }
    Registry.SetStarTemperature(Info.TemperatureK);
    ForEachPlanet(Info.SystemID, [&](FName Name, const FAstroExoplanetRow& P) { Registry.SetAppearanceClass(Name, P.AppearanceClass); });
    Registry.LoadTerrain(GetDefault<UAstroBodiesSettings>()->TerrainTable.LoadSynchronous(), FPaths::ProjectContentDir());
    return true;
}
