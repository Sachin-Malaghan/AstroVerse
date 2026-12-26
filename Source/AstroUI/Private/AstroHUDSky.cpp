// The astronomer's part of the HUD: constellation figures, star names, the selected star's card and
// the interstellar flight instruments. See CLAUDE.md "Interstellar".
#include "AstroHUDWidget.h"
#include "AstroInterstellarSubsystem.h"
#include "AstroMissionSubsystem.h"
#include "AstroScaleDomainSubsystem.h"
#include "AstroSimulationSubsystem.h"
#include "AstroStarCatalog.h"
#include "AstroStarSkyActor.h"
#include "AstroUIFormat.h"
#include "Blueprint/WidgetLayoutLibrary.h"
#include "Camera/PlayerCameraManager.h"
#include "Blueprint/WidgetTree.h"
#include "Components/Border.h"
#include "Components/BorderSlot.h"
#include "Components/Button.h"
#include "Components/VerticalBox.h"
#include "Components/VerticalBoxSlot.h"
#include "Components/CanvasPanel.h"
#include "Components/CanvasPanelSlot.h"
#include "Components/TextBlock.h"
#include "GameFramework/PlayerController.h"
#include "HAL/IConsoleManager.h"
#include "Math/AstroConstants.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Physics/Relativity.h"
#include "Styling/CoreStyle.h"

static TAutoConsoleVariable<int32> CVarAstroUIConstellations(TEXT("astro.UI.Constellations"), 0, TEXT("Show constellation figures and names."));
static TAutoConsoleVariable<int32> CVarAstroUIStarNames(TEXT("astro.UI.StarNames"), 1, TEXT("Show names of the brightest stars."));

static TAutoConsoleVariable<int32> CVarAstroUIWelcome(TEXT("astro.UI.Welcome"), 1, TEXT("Show the opening screen."));

namespace
{
    constexpr double LightYearsPerParsec = FAstroStarCatalog::LightYearsPerParsec;

    FString SpectralColour(double T)
    {
        return T > 25000 ? TEXT("blue") : T > 9500 ? TEXT("blue-white") : T > 7300 ? TEXT("white") : T > 6000 ? TEXT("yellow-white")
             : T > 5200 ? TEXT("yellow") : T > 3700 ? TEXT("orange") : TEXT("red");
    }

    FString Years(double Y)
    {
        return Y < 2.0 ? FString::Printf(TEXT("%.2f years"), Y) : Y < 100.0 ? FString::Printf(TEXT("%.1f years"), Y) : FString::Printf(TEXT("%s years"), *AstroUIFormat::Number(Y));
    }

    FString YearsDays(double Seconds)
    {
        const double Y = Seconds / AstroConstants::SecondsPerJulianYear;
        const int32 Whole = FMath::FloorToInt32(Y);
        const int32 Days = FMath::FloorToInt32((Y - Whole) * 365.25);
        if (Whole == 0 && Days < 3)
        {
            return FString::Printf(TEXT("%.1f hours"), Seconds / 3600.0);
        }
        return Whole == 0 ? FString::Printf(TEXT("%d days"), Days) : FString::Printf(TEXT("%d y %03d d"), Whole, Days);
    }
}

bool UAstroHUDWidget::ProjectStar(int32 Index, FVector2D& OutScreen, double* OutMagnitude) const
{
    const UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    const FAstroStarCatalog& Catalog = FAstroStarCatalog::Get();
    APlayerController* PC = GetOwningPlayer();
    const FAstroVector3d Rel = Catalog.GetStars()[Index].Position() - Sim->GetObserverPc();
    const double D = Rel.Length();
    if (D < 1e-5)
    {
        return false; // the star we are at is a body, with its own label
    }
    if (OutMagnitude)
    {
        *OutMagnitude = Catalog.GetStars()[Index].AbsoluteMagnitude + 5.0 * FMath::LogX(10.0, D / 10.0);
    }
    const FAstroVector3d Seen = Relativity::Aberrate(Rel / D, Sim->GetObserverBeta());
    return !IsBlocked(Seen, TNumericLimits<double>::Max()) && Project(PC->PlayerCameraManager->GetCameraLocation() + Sim->SimToEngineDirection(Seen) * 1.0e7, OutScreen);
}

void UAstroHUDWidget::UpdateStars()
{
    const UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    const UAstroScaleDomainSubsystem* Domains = UAstroScaleDomainSubsystem::Get(this);
    APlayerController* PC = GetOwningPlayer();
    const FAstroStarCatalog& Catalog = FAstroStarCatalog::Get();
    // Anything already under way (a key, a click in the body list, a script) counts as a choice.
    const UAstroMissionSubsystem* Mission = UAstroMissionSubsystem::Get(this);
    if (Welcome && (CVarAstroUIWelcome.GetValueOnGameThread() == 0 || !SelectedBody.IsNone() || (Mission && Mission->GetStatus().bActive)))
    {
        CloseWelcome();
    }
    SiteLabelLayer->SetVisibility(Welcome ? ESlateVisibility::Collapsed : ESlateVisibility::HitTestInvisible);
    int32 Used = 0;
    const float Scale = UWidgetLayoutLibrary::GetViewportScale(this);
    const FVector2D View = UWidgetLayoutLibrary::GetViewportSize(this);
    const double Limit = AAstroStarSkyActor::GetLimitMagnitude(this);
    const bool bShow = !bCompact && Sim && Sim->IsReady() && PC && PC->PlayerCameraManager && Catalog.GetStars().Num() > 0
        && !(Domains && Domains->GetDomain() == EAstroScaleDomain::Galaxy) && Limit > 0.0;
    TArray<FVector2D> Placed;
    auto Crowded = [&](const FVector2D& S)
    {
        return Placed.ContainsByPredicate([&](const FVector2D& P) { return FMath::Abs(P.X - S.X) < 90.0 && FMath::Abs(P.Y - S.Y) < 15.0; });
    };
    auto Label = [&](const FString& Text, const FVector2D& Screen, const FLinearColor& Colour, const FVector2D& Offset)
    {
        Placed.Add(Screen);
        if (Used >= StarLabels.Num())
        {
            UTextBlock* Text0 = MakeText(12, FLinearColor::White);
            UCanvasPanelSlot* LabelSlot = SiteLabelLayer->AddChildToCanvas(Text0);
            LabelSlot->SetAutoSize(true);
            StarLabels.Add(Text0);
        }
        UTextBlock* L = StarLabels[Used++];
        L->SetText(FText::FromString(Text));
        L->SetColorAndOpacity(FSlateColor(Colour));
        Cast<UCanvasPanelSlot>(L->Slot)->SetPosition(Screen / Scale + Offset);
        L->SetVisibility(ESlateVisibility::HitTestInvisible);
    };
    auto InView = [&](const FVector2D& S) { return S.X > 0 && S.Y > 0 && S.X < View.X && S.Y < View.Y; };

    if (bShow)
    {
        if (CVarAstroUIConstellations.GetValueOnGameThread() != 0)
        {
            for (const FAstroConstellation& C : Catalog.GetConstellations())
            {
                FVector2D Sum = FVector2D::ZeroVector;
                int32 Count = 0;
                for (const TArray<int32>& Polyline : C.Lines)
                {
                    FScreenLine Line;
                    Line.Color = FLinearColor(0.42f, 0.6f, 0.95f, 0.42f);
                    Line.Thickness = 1.2f;
                    for (int32 Index : Polyline)
                    {
                        FVector2D S;
                        if (ProjectStar(Index, S))
                        {
                            Line.Points.Add(S / Scale);
                            if (InView(S)) { Sum += S; ++Count; }
                        }
                        else
                        {
                            if (Line.Points.Num() > 1) { ScreenLines.Add(Line); }
                            Line.Points.Reset();
                        }
                    }
                    if (Line.Points.Num() > 1) { ScreenLines.Add(MoveTemp(Line)); }
                }
                if (Count >= 2 && Sim->GetObserverBeta().Length() < 0.5) // names pile up once the sky contracts
                {
                    Label(C.Name, Sum / Count, FLinearColor(0.5f, 0.68f, 1.0f, 0.75f), FVector2D(-30, 6));
                }
            }
        }
        const int32 Selected = SelectedStarIndex();
        const UAstroInterstellarSubsystem* Flight = UAstroInterstellarSubsystem::Get(this);
        const bool bFlying = Flight && Flight->IsFlying();
        if (!Sim->IsHomeSystem() || bFlying)
        {
            // Where home is: always worth knowing.
            FVector2D S;
            if (AAstroStarSkyActor::IsLocalStarInSky(this) || !Sim->IsHomeSystem())
            {
                if (ProjectStar(FAstroStarCatalog::SunIndex, S) && InView(S))
                {
                    Label(FString::Printf(TEXT("The Sun - home, %.2f ly"), Sim->GetObserverPc().Length() * LightYearsPerParsec), S, FLinearColor(1.0f, 0.85f, 0.45f, 0.95f), FVector2D(9, -8));
                }
            }
        }
        const int32 Target = bFlying ? Flight->GetTarget().StarIndex : Selected;
        FVector2D TargetScreen;
        if (Catalog.GetStars().IsValidIndex(Target) && Target != FAstroStarCatalog::SunIndex && ProjectStar(Target, TargetScreen) && InView(TargetScreen)
            && !(bFlying && Sim->GetSystem().StarIndex == Target && !AAstroStarSkyActor::IsLocalStarInSky(this)))
        {
            Label(FString::Printf(TEXT("[ ]  %s"), *Catalog.DisplayName(Target)), TargetScreen, FLinearColor(1.0f, 0.78f, 0.38f, 1.0f), FVector2D(-7, -9));
        }
        // Names of the brightest stars as seen from here (from Alpha Centauri, the Sun is one of them).
        if (CVarAstroUIStarNames.GetValueOnGameThread() != 0)
        {
            const double NameLimit = FMath::Min(1.7 + (Limit - 6.8) * 0.8, Limit - 1.0);
            for (int32 Index : Catalog.GetProperlyNamed())
            {
                FVector2D S;
                double Mag = 0.0;
                if (Index != Selected && Index != FAstroStarCatalog::SunIndex && ProjectStar(Index, S, &Mag) && Mag < NameLimit && InView(S) && !Crowded(S))
                {
                    Label(Catalog.DisplayName(Index), S, FLinearColor(0.72f, 0.76f, 0.86f, 0.6f), FVector2D(8, -7));
                }
            }
        }
    }
    for (int32 i = Used; i < StarLabels.Num(); ++i)
    {
        StarLabels[i]->SetVisibility(ESlateVisibility::Collapsed);
    }
}

int32 UAstroHUDWidget::SelectedStarIndex() const
{
    if (SelectedBody != StarCardFor)
    {
        // Resolving is a table lookup: only when the selection changes.
        StarCardFor = SelectedBody;
        StarCard = FAstroStarSystemInfo();
        const UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
        if (!Sim || Sim->FindBodyIndex(SelectedBody) != INDEX_NONE || !FAstroStarSystems::Resolve(SelectedBody, StarCard))
        {
            StarCard.StarIndex = INDEX_NONE;
        }
    }
    return StarCard.StarIndex;
}

bool UAstroHUDWidget::UpdateStarFacts()
{
    const int32 Index = SelectedStarIndex();
    const UAstroSimulationSubsystem* Sim = UAstroSimulationSubsystem::Get(this);
    const FAstroStarCatalog& Catalog = FAstroStarCatalog::Get();
    if (!Sim || !Catalog.GetStars().IsValidIndex(Index))
    {
        return false;
    }
    const FAstroStarName* Name = Catalog.FindName(Index);
    const FAstroVector3d Rel = StarCard.PositionPc - Sim->GetObserverPc();
    const double Ly = Rel.Length() * LightYearsPerParsec;
    FactsTitle->SetText(FText::FromString(StarCard.DisplayName));
    FString Head = Name && !Name->Name.IsEmpty() && !Name->Designation.IsEmpty() ? Name->Designation + TEXT("\n") : FString();
    FactsSummary->SetText(FText::FromString(Head + StarCard.Summary));

    TArray<FString> Lines;
    const bool bDistance = !Name || Name->bDistanceKnown;
    if (bDistance)
    {
        Lines.Add(FString::Printf(TEXT("Distance  %s light-years"), *AstroUIFormat::Number(Ly, Ly < 100.0 ? 2 : 0)));
        // The light arriving now left the star this long ago.
        const double Year = Sim->GetSimulation().GetSimSeconds() / AstroConstants::SecondsPerJulianYear + 2000.0;
        Lines.Add(FString::Printf(TEXT("The light you see left it %s"), Year - Ly > 0.0 ? *FString::Printf(TEXT("in the year %d"), FMath::FloorToInt32(Year - Ly)) : *FString::Printf(TEXT("%s years ago"), *AstroUIFormat::Number(Ly))));
    }
    else
    {
        Lines.Add(TEXT("Distance  not measured (too far for Hipparcos)"));
    }
    Lines.Add(FString::Printf(TEXT("Brightness from here  magnitude %.2f"), Catalog.ApparentMagnitude(Index, Sim->GetObserverPc())));
    Lines.Add(FString::Printf(TEXT("Temperature  %s K  (%s)"), *AstroUIFormat::Number(StarCard.TemperatureK), *SpectralColour(StarCard.TemperatureK)));
    if (!StarCard.SpectralType.IsEmpty())
    {
        Lines.Add(TEXT("Spectral type  ") + StarCard.SpectralType);
    }
    if (bDistance)
    {
        const TCHAR* About = StarCard.bMeasured ? TEXT("") : TEXT("about ");
        Lines.Add(FString::Printf(TEXT("Radius  %s%.2f Suns"), About, StarCard.RadiusSun));
        Lines.Add(FString::Printf(TEXT("Luminosity  %s%s Suns"), About, StarCard.LuminositySun < 0.1 ? *FString::Printf(TEXT("%.5f"), StarCard.LuminositySun) : *AstroUIFormat::Number(StarCard.LuminositySun, StarCard.LuminositySun < 100.0 ? 1 : 0)));
        Lines.Add(StarCard.PlanetCount > 0 ? FString::Printf(TEXT("Confirmed planets  %d"), StarCard.PlanetCount) : FString(TEXT("Planets  none in our catalogue (within 49 ly)")));
        double TripLy = 0.0, Crew = 0.0, EarthTime = 0.0;
        UAstroInterstellarSubsystem::Estimate(this, StarCard, TripLy, Crew, EarthTime);
        Lines.Add(TEXT(""));
        Lines.Add(FString::Printf(TEXT("Flight at 1 g:  %s on board, %s on Earth"), *Years(Crew), *Years(EarthTime)));
    }
    Lines.Add(TEXT(""));
    Lines.Add(bDistance ? TEXT("T to fly there.   F to centre it, Z / X telescope.") : TEXT("F to centre it, Z / X telescope."));
    FactsStats->SetText(FText::FromString(FString::Join(Lines, TEXT("\n"))));
    return true;
}

FString UAstroHUDWidget::InterstellarText() const
{
    const UAstroInterstellarSubsystem* Flight = UAstroInterstellarSubsystem::Get(this);
    if (!Flight || !Flight->IsFlying())
    {
        return FString();
    }
    const Relativity::FTripState& S = Flight->GetState();
    constexpr double Ly = FAstroStarCatalog::MetersPerParsec / LightYearsPerParsec;
    // Close to 1 the nines matter: 0.99871 c.
    const FString Speed = S.Beta < 0.1 ? AstroUIFormat::Speed(S.Beta * Relativity::C)
                        : S.Beta < 0.99 ? FString::Printf(TEXT("%.3f c"), S.Beta) : FString::Printf(TEXT("%.5f c"), S.Beta);
    const double Flip = Flight->GetFlip();
    const TCHAR* Burn = Flip < -0.98 ? TEXT("accelerating at 1 g") : Flip > 0.98 ? TEXT("braking at 1 g") : TEXT("engines off, turning around");
    FString Text = FString::Printf(TEXT("SPEED  %s     gamma %.2f     %s\n"), *Speed, S.Gamma, Burn);
    Text += FString::Printf(TEXT("Travelled %s     to go %s\n\n"), S.TravelledMeters < 0.01 * Ly ? *AstroUIFormat::Distance(S.TravelledMeters) : *FString::Printf(TEXT("%.2f ly"), S.TravelledMeters / Ly),
        S.RemainingMeters < 0.01 * Ly ? *AstroUIFormat::Distance(S.RemainingMeters) : *FString::Printf(TEXT("%.2f ly"), S.RemainingMeters / Ly));
    Text += FString::Printf(TEXT("SHIP CLOCK   %s\nEARTH CLOCK  %s"), *YearsDays(S.ProperSeconds), *YearsDays(S.CoordinateSeconds));
    const double Younger = S.CoordinateSeconds - S.ProperSeconds;
    if (Younger > 5.0 * AstroConstants::SecondsPerDay)
    {
        Text += FString::Printf(TEXT("\nThe crew is %s younger than if they had stayed home."), *YearsDays(Younger));
    }
    return Text;
}

void UAstroHUDWidget::BuildWelcome()
{
    if (FParse::Param(FCommandLine::Get(), TEXT("AstroTour")))
    {
        return; // kiosk: straight into the tour
    }
    Welcome = WidgetTree->ConstructWidget<UBorder>();
    Welcome->SetBrushColor(FLinearColor(0.008f, 0.012f, 0.028f, 0.90f));
    Welcome->SetPadding(FMargin(44, 32));
    UVerticalBox* Box = WidgetTree->ConstructWidget<UVerticalBox>();
    Welcome->AddChild(Box);
    UTextBlock* Title = MakeText(44, FLinearColor(1.0f, 0.86f, 0.55f, 1.0f));
    Title->SetText(FText::FromString(TEXT("AstroVerse")));
    Box->AddChildToVerticalBox(Title)->SetHorizontalAlignment(HAlign_Center);
    UTextBlock* Tag = MakeText(15, FLinearColor(0.7f, 0.77f, 0.9f, 1.0f));
    Tag->SetText(FText::FromString(TEXT("The real sky, at true scale. How will you begin?")));
    UVerticalBoxSlot* TagSlot = Box->AddChildToVerticalBox(Tag);
    TagSlot->SetHorizontalAlignment(HAlign_Center);
    TagSlot->SetPadding(FMargin(0, 2, 0, 22));

    auto Choice = [&](const TCHAR* Name, const TCHAR* What, const FLinearColor& Colour)
    {
        UTextBlock* Label = nullptr;
        UButton* Button = MakeButton(Name, Label);
        Label->SetFont(FCoreStyle::GetDefaultFontStyle("Bold", 19));
        Label->SetJustification(ETextJustify::Center);
        Button->SetBackgroundColor(Colour);
        Box->AddChildToVerticalBox(Button);
        UTextBlock* Note = MakeText(13, FLinearColor(0.62f, 0.68f, 0.78f, 1.0f));
        Note->SetText(FText::FromString(What));
        UVerticalBoxSlot* NoteSlot = Box->AddChildToVerticalBox(Note);
        NoteSlot->SetHorizontalAlignment(HAlign_Center);
        NoteSlot->SetPadding(FMargin(0, 3, 0, 14));
        return Button;
    };
    Choice(TEXT("LAUNCH INTO SPACE"), TEXT("Ride a real rocket to orbit, board Odyssey, and choose a planet or another star"), FLinearColor(0.42f, 0.15f, 0.05f, 1.0f))
        ->OnClicked.AddDynamic(this, &UAstroHUDWidget::OnWelcomeJourney);
    Choice(TEXT("STARGAZE"), TEXT("Tonight's sky from a mountain top: constellations, and a telescope (hold Z)"), FLinearColor(0.07f, 0.12f, 0.32f, 1.0f))
        ->OnClicked.AddDynamic(this, &UAstroHUDWidget::OnWelcomeStargaze);
    Choice(TEXT("GUIDED TOUR"), TEXT("Sit back: the Sun, every planet, and out to the whole Milky Way"), FLinearColor(0.07f, 0.22f, 0.2f, 1.0f))
        ->OnClicked.AddDynamic(this, &UAstroHUDWidget::OnWelcomeTour);
    Choice(TEXT("EXPLORE FREELY"), TEXT("Click any planet, moon or star.   F1 shows the controls, Home brings you back to Earth"), FLinearColor(0.1f, 0.12f, 0.18f, 1.0f))
        ->OnClicked.AddDynamic(this, &UAstroHUDWidget::OnWelcomeExplore);

    UCanvasPanelSlot* Slot0 = Root->AddChildToCanvas(Welcome);
    Slot0->SetAnchors(FAnchors(0.5f, 0.5f));
    Slot0->SetAlignment(FVector2D(0.5f, 0.5f));
    Slot0->SetAutoSize(true);
    Slot0->SetZOrder(50);
}

void UAstroHUDWidget::CloseWelcome()
{
    if (Welcome)
    {
        Welcome->RemoveFromParent();
        Welcome = nullptr;
    }
}

void UAstroHUDWidget::OnWelcomeJourney()
{
    CloseWelcome();
    ToggleMissionPanel(); // pick the rocket, then LAUNCH
}

void UAstroHUDWidget::OnWelcomeStargaze()
{
    CloseWelcome();
    OnCommand.Broadcast(TEXT("Stargaze"));
}

void UAstroHUDWidget::OnWelcomeTour()
{
    CloseWelcome();
    OnCommand.Broadcast(TEXT("Tour"));
}

void UAstroHUDWidget::OnWelcomeExplore()
{
    CloseWelcome();
    ShowToast(TEXT("Double-click a planet to fly to it. Click a star to learn about it."), 8.0f);
}
