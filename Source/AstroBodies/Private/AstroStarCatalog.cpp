// See CLAUDE.md "Interstellar".
#include "AstroStarCatalog.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Physics/Relativity.h"

DEFINE_LOG_CATEGORY_STATIC(LogAstroSky, Log, All);

namespace
{
    // One CSV record; build_sky.py quotes only fields that contain a comma or a quote.
    TArray<FString> SplitCsv(const FString& Line)
    {
        TArray<FString> Out;
        FString Field;
        bool bQuoted = false;
        for (int32 i = 0; i < Line.Len(); ++i)
        {
            const TCHAR Ch = Line[i];
            if (Ch == TEXT('"'))
            {
                if (bQuoted && i + 1 < Line.Len() && Line[i + 1] == TEXT('"')) { Field += Ch; ++i; }
                else { bQuoted = !bQuoted; }
            }
            else if (Ch == TEXT(',') && !bQuoted) { Out.Add(MoveTemp(Field)); Field.Reset(); }
            else { Field += Ch; }
        }
        Out.Add(MoveTemp(Field));
        return Out;
    }

    void ForEachRecord(const FString& File, int32 Columns, TFunctionRef<void(TArray<FString>&)> Visit)
    {
        TArray<FString> Lines;
        if (!FFileHelper::LoadFileToStringArray(Lines, *FPaths::Combine(FPaths::ProjectContentDir(), TEXT("Sky"), File)))
        {
            UE_LOG(LogAstroSky, Warning, TEXT("Missing Content/Sky/%s (run Tools/Data/build_sky.py)"), *File);
            return;
        }
        for (int32 i = 1; i < Lines.Num(); ++i)
        {
            TArray<FString> Fields = SplitCsv(Lines[i]);
            if (Fields.Num() >= Columns)
            {
                Visit(Fields);
            }
        }
    }

    // V-band bolometric correction (Pecaut & Mamajek 2013, rounded), as in build_sky.py.
    double BolometricCorrection(double T)
    {
        static const double Table[][2] = { { 2400, -5.0 }, { 2700, -4.2 }, { 3000, -3.1 }, { 3300, -2.2 }, { 3700, -1.4 }, { 4200, -0.9 },
            { 5000, -0.3 }, { 5772, -0.08 }, { 7000, 0.0 }, { 9000, -0.1 }, { 12000, -0.6 }, { 20000, -2.0 }, { 35000, -3.3 }, { 45000, -4.0 } };
        constexpr int32 N = UE_ARRAY_COUNT(Table);
        for (int32 i = 1; i < N; ++i)
        {
            if (T <= Table[i][0])
            {
                const double U = FMath::Clamp((T - Table[i - 1][0]) / (Table[i][0] - Table[i - 1][0]), 0.0, 1.0);
                return FMath::Lerp(Table[i - 1][1], Table[i][1], U);
            }
        }
        return Table[N - 1][1];
    }
}

const FAstroStarCatalog& FAstroStarCatalog::Get()
{
    static FAstroStarCatalog Catalog = []() { FAstroStarCatalog C; C.Load(); return C; }();
    return Catalog;
}

void FAstroStarCatalog::Load()
{
    const double Start = FPlatformTime::Seconds();
    TArray<uint8> Bytes;
    const FString Path = FPaths::Combine(FPaths::ProjectContentDir(), TEXT("Sky/stars.bin"));
    if (!FFileHelper::LoadFileToArray(Bytes, *Path) || Bytes.Num() < 12 || FMemory::Memcmp(Bytes.GetData(), "ASKY", 4) != 0)
    {
        UE_LOG(LogAstroSky, Warning, TEXT("No star catalogue at %s (run Tools/Data/build_sky.py)"), *Path);
        return;
    }
    uint32 Count = 0;
    FMemory::Memcpy(&Count, Bytes.GetData() + 8, 4);
    static_assert(sizeof(FAstroCatalogStar) == 20, "stars.bin record layout");
    if (Bytes.Num() != static_cast<int64>(12) + static_cast<int64>(Count) * sizeof(FAstroCatalogStar))
    {
        UE_LOG(LogAstroSky, Warning, TEXT("stars.bin is truncated"));
        return;
    }
    Stars.SetNumUninitialized(Count);
    FMemory::Memcpy(Stars.GetData(), Bytes.GetData() + 12, Count * sizeof(FAstroCatalogStar));

    ForEachRecord(TEXT("star_names.csv"), 6, [this](TArray<FString>& F)
    {
        const int32 Index = FCString::Atoi(*F[0]);
        if (!Stars.IsValidIndex(Index))
        {
            return;
        }
        FAstroStarName& N = Names.Add(Index);
        N.Name = MoveTemp(F[1]);
        N.Designation = MoveTemp(F[2]);
        N.Constellation = MoveTemp(F[3]);
        N.SpectralType = MoveTemp(F[4]);
        N.bDistanceKnown = F[5] == TEXT("1");
        if (!N.Name.IsEmpty())
        {
            ProperlyNamed.Add(Index);
        }
    });
    ProperlyNamed.Sort([this](int32 A, int32 B) { return ApparentMagnitude(A, FAstroVector3d()) < ApparentMagnitude(B, FAstroVector3d()); });

    ForEachRecord(TEXT("constellations.csv"), 4, [this](TArray<FString>& F)
    {
        FAstroConstellation& C = Constellations.AddDefaulted_GetRef();
        C.Id = F[0];
        C.Name = F[1];
        C.Meaning = F[2];
        TArray<FString> Polylines;
        F[3].ParseIntoArray(Polylines, TEXT("|"));
        for (const FString& P : Polylines)
        {
            TArray<FString> Parts;
            P.ParseIntoArray(Parts, TEXT(" "));
            TArray<int32>& Line = C.Lines.AddDefaulted_GetRef();
            for (const FString& S : Parts)
            {
                const int32 Index = FCString::Atoi(*S);
                if (Stars.IsValidIndex(Index)) { Line.Add(Index); }
            }
        }
    });
    ForEachRecord(TEXT("messier.csv"), 8, [this](TArray<FString>& F)
    {
        FAstroMessierObject& M = Messier.AddDefaulted_GetRef();
        M.Id = F[0];
        M.Name = F[1];
        M.Kind = F[2];
        M.Magnitude = FCString::Atod(*F[3]);
        M.SizeArcmin = FCString::Atod(*F[4]);
        M.Direction = FAstroVector3d(FCString::Atod(*F[5]), FCString::Atod(*F[6]), FCString::Atod(*F[7]));
    });
    UE_LOG(LogAstroSky, Log, TEXT("Star catalogue: %d stars, %d names, %d constellations, %d Messier objects in %.0f ms"),
        Stars.Num(), Names.Num(), Constellations.Num(), Messier.Num(), (FPlatformTime::Seconds() - Start) * 1000.0);
}

FString FAstroStarCatalog::DisplayName(int32 Index) const
{
    if (Index == SunIndex)
    {
        return TEXT("Sun");
    }
    const FAstroStarName* N = FindName(Index);
    return N && !N->Display().IsEmpty() ? N->Display() : FString::Printf(TEXT("Star %d"), Index);
}

double FAstroStarCatalog::ApparentMagnitude(int32 Index, const FAstroVector3d& ObserverPc) const
{
    const FAstroCatalogStar& S = Stars[Index];
    const double D = FMath::Max((S.Position() - ObserverPc).Length(), 1e-9);
    return S.AbsoluteMagnitude + 5.0 * FMath::LogX(10.0, D / 10.0);
}

void FAstroStarCatalog::EstimatePhysical(int32 Index, double& OutLuminosity, double& OutRadius, double& OutMass) const
{
    const FAstroCatalogStar& S = Stars[Index];
    const double T = S.TemperatureK;
    OutLuminosity = FMath::Pow(10.0, 0.4 * (4.74 - (S.AbsoluteMagnitude + BolometricCorrection(T))));
    OutRadius = FMath::Sqrt(OutLuminosity) * FMath::Square(5772.0 / T);
    const FAstroStarName* N = FindName(Index);
    // "DA2" is a white dwarf; "dM5.5e" is a red dwarf.
    const bool bWhiteDwarf = OutRadius < 0.05 || (N && N->SpectralType.Len() > 1 && N->SpectralType[0] == TEXT('D')
        && FString(TEXT("ABCOQZ")).Contains(N->SpectralType.Mid(1, 1), ESearchCase::CaseSensitive));
    OutMass = bWhiteDwarf ? 0.6 : OutLuminosity > 0.03 ? FMath::Pow(OutLuminosity, 0.25) : 0.08 + 0.5 * FMath::Pow(OutLuminosity, 0.25);
    OutMass = FMath::Clamp(OutMass, 0.08, 60.0);
}

int32 FAstroStarCatalog::FindNearDirection(const FAstroVector3d& ApparentDirection, const FAstroVector3d& ObserverPc, const FAstroVector3d& Beta,
    double MaxAngleRad, double LimitMagnitude) const
{
    const double MinCos = FMath::Cos(MaxAngleRad);
    int32 Best = INDEX_NONE;
    double BestScore = TNumericLimits<double>::Max();
    for (int32 i = 0; i < Stars.Num(); ++i)
    {
        const FAstroVector3d Rel = Stars[i].Position() - ObserverPc;
        const double D = Rel.Length();
        if (D < 1e-5) // the star we are at (drawn as a body): 2 AU
        {
            continue;
        }
        const double Cos = Relativity::Aberrate(Rel / D, Beta).Dot(ApparentDirection);
        if (Cos < MinCos)
        {
            continue;
        }
        const double Mag = Stars[i].AbsoluteMagnitude + 5.0 * FMath::LogX(10.0, D / 10.0);
        if (Mag > LimitMagnitude)
        {
            continue;
        }
        // A magnitude counts as much as 6% of the search radius.
        const double Score = FMath::Acos(FMath::Min(Cos, 1.0)) / MaxAngleRad + 0.06 * Mag;
        if (Score < BestScore)
        {
            BestScore = Score;
            Best = i;
        }
    }
    return Best;
}
