#pragma once
#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "BodyFactsRow.h"
#include "AstroStarSystems.h"
#include "Math/AstroVector3d.h"
#include "AstroHUDWidget.generated.h"
// God-mode time HUD + teaching-mode facts panel, built entirely in C++ (no widget assets).
// Desktop: full-screen overlay with body markers. VR: the same widget in compact mode on a
// world-space wrist panel (no screen-space markers). See CLAUDE.md Phase 11.

class UBorder;
class UButton;
class UCanvasPanel;
class UProgressBar;
class UTextBlock;
class UVerticalBox;
class UAstroHUDWidget;

// One clickable entry in the body list (a dynamic delegate can't carry the body's name).
UCLASS()
class ASTROUI_API UAstroBodyButtonHandler : public UObject
{
    GENERATED_BODY()
public:
    FName BodyID;
    TWeakObjectPtr<UAstroHUDWidget> HUD;
    UFUNCTION() void OnClicked();
};

// A toggle button in the view-options bar (orbits, labels, ...), bound to a console variable.
UCLASS()
class ASTROUI_API UAstroToggleHandler : public UObject
{
    GENERATED_BODY()
public:
    FString CVarName;
    FString Label;
    TWeakObjectPtr<UTextBlock> Text;
    UFUNCTION() void OnClicked();
    void Refresh() const;
};

DECLARE_MULTICAST_DELEGATE_OneParam(FOnAstroBodyRequested, FName);
// "Tour", "Stargaze" - the same commands as the pause menu.
DECLARE_MULTICAST_DELEGATE_OneParam(FOnAstroHUDCommand, FName);
// Mission panel: destination and whether you pilot it.
DECLARE_MULTICAST_DELEGATE_ThreeParams(FOnAstroMissionRequested, FName /*Destination*/, bool /*bPilot*/, FName /*Vehicle*/);

UCLASS()
class ASTROUI_API UAstroHUDWidget : public UUserWidget
{
    GENERATED_BODY()

public:
    // Compact = VR wrist panel: time bar and facts only.
    void SetCompact(bool bInCompact);

    void SetSelectedBody(FName BodyID);
    FName GetSelectedBody() const { return SelectedBody; }
    // One line under the time bar: "Near Earth - 412 km - 7.7 km/s - co-rotating".
    void SetViewerStatus(const FString& Status);
    void ShowToast(const FString& Message, float Seconds = 4.0f);
    // Multi-line narration panel (guided tour).
    void ShowCaption(const FString& Title, const FString& Text, const FString& Footer);
    void HideCaption();
    void SetFacts(const TMap<FName, FAstroBodyFactsRow>* InFacts) { Facts = InFacts; }
    void ToggleHelp();
    // Local-time display zone for a surface site (vastu / field planning); off = this PC's zone.
    void SetSiteTimeZone(bool bEnabled, double UtcOffsetHours);

    // The body list asks for a body (select + fly into orbit); AstroApp acts on it.
    FOnAstroBodyRequested OnBodyRequested;
    FOnAstroHUDCommand OnCommand;
    void CloseWelcome();
    FOnAstroMissionRequested OnMissionRequested;
    void ToggleMissionPanel() { OnMissionButtonClicked(); }
    void RequestBody(FName BodyID) { OnBodyRequested.Broadcast(BodyID); }

protected:
    virtual void NativeOnInitialized() override;
    virtual void NativeTick(const FGeometry& MyGeometry, float InDeltaTime) override;
    // Orbit lines (Solar System Scope style), drawn as screen-space polylines.
    virtual int32 NativePaint(const FPaintArgs& Args, const FGeometry& AllottedGeometry, const FSlateRect& MyCullingRect,
        FSlateWindowElementList& OutDrawElements, int32 LayerId, const FWidgetStyle& InWidgetStyle, bool bParentEnabled) const override;

private:
    void Build();
    void UpdateTimeBar();
    void UpdateMarkers();
    void UpdateFacts();
    void UpdateTravel();
    void UpdateSite();
    void UpdateSkyGuide();
    void UpdateSunPointer();
    void UpdateMission();
    // AstroHUDSky.cpp: constellations, star names, the selected star, interstellar instruments.
    void UpdateStars();
    bool UpdateStarFacts();
    int32 SelectedStarIndex() const;
    // World to viewport pixels with the frame's view matrix, worked out once: the engine's
    // ProjectWorldLocationToScreen rebuilds it on every call, and the HUD projects thousands of points.
    void CacheProjection();
    bool Project(const FVector& World, FVector2D& OutScreen) const;
    FMatrix ViewProjection = FMatrix::Identity;
    FIntRect ViewRect;
    // Bodies big enough in the sky to hide what is behind them (the ground underfoot included).
    struct FBlocker { FAstroVector3d Direction; double Distance = 0.0, CosRadius = 0.0; };
    TArray<FBlocker> Blockers;
    bool IsBlocked(const FAstroVector3d& Direction, double Distance) const;
    bool ProjectStar(int32 Index, FVector2D& OutScreen, double* OutMagnitude = nullptr) const;
    FString InterstellarText() const;
    UPROPERTY() TArray<TObjectPtr<UTextBlock>> StarLabels;
    mutable FName StarCardFor;
    mutable FAstroStarSystemInfo StarCard;
    // The opening screen: ways to begin. Any choice (or Esc) closes it.
    void BuildWelcome();
    UFUNCTION() void OnWelcomeJourney();
    UFUNCTION() void OnWelcomeStargaze();
    UFUNCTION() void OnWelcomeTour();
    UFUNCTION() void OnWelcomeExplore();
    UPROPERTY() TObjectPtr<UBorder> Welcome;
    UFUNCTION() void OnMissionScopeClicked();
    UPROPERTY() TObjectPtr<UTextBlock> MissionScopeText;
    UPROPERTY() TObjectPtr<UWidget> MissionScopeButton;
    bool bMissionStars = false; // the picker lists other stars instead of this system's bodies
    FName MissionStar;
    FName BuiltForSystem;       // star system the lists and orbit lines were built for
    bool bMissionCaption = false;
    void DockCaption(bool bMissionLayout);
    UPROPERTY() TObjectPtr<class UCanvasPanelSlot> CaptionSlot;
    UPROPERTY() TObjectPtr<class USizeBox> CaptionSizeBox;
    UPROPERTY() TObjectPtr<UTextBlock> MissionButtonLabel;
    void UpdateOrbits(float DeltaTime);
    void UpdateBodyList();
    void AddToggle(class UHorizontalBox* Row, const FString& Label, const FString& CVar);
    UTextBlock* MakeText(int32 Size, const FLinearColor& Color = FLinearColor(0.92f, 0.94f, 1.0f, 1.0f));
    UButton* MakeButton(const FString& Label, UTextBlock*& OutLabel);

    UFUNCTION() void OnRewindClicked();
    UFUNCTION() void OnPauseClicked();
    UFUNCTION() void OnSlowerClicked();
    UFUNCTION() void OnFasterClicked();
    UFUNCTION() void OnLiveClicked();
    UFUNCTION() void OnMissionButtonClicked();
    UFUNCTION() void OnMissionPrevClicked();
    UFUNCTION() void OnMissionNextClicked();
    UFUNCTION() void OnMissionModeClicked();
    UFUNCTION() void OnMissionVehiclePrevClicked();
    UFUNCTION() void OnMissionVehicleNextClicked();
    void StepVehicle(int32 Step);
    UPROPERTY() TObjectPtr<UTextBlock> MissionVehicleText;
    UPROPERTY() TObjectPtr<UWidget> MissionVehicleRow;
    FName MissionVehicle;
    UFUNCTION() void OnMissionLaunchClicked();
    void RefreshMissionPanel(int32 Step);
    UPROPERTY() TObjectPtr<UBorder> MissionPanel;
    UPROPERTY() TObjectPtr<UTextBlock> MissionDestText;
    UPROPERTY() TObjectPtr<UTextBlock> MissionModeText;
    UPROPERTY() TObjectPtr<UTextBlock> MissionHeadText;
    UPROPERTY() TObjectPtr<UTextBlock> MissionInfoText;
    UPROPERTY() TObjectPtr<UTextBlock> MissionGoText;
    UPROPERTY() TObjectPtr<UWidget> MissionDestRow;
    UPROPERTY() TObjectPtr<UWidget> MissionModeButton;
    bool bMissionChoosing = false; // panel is in "choose destination in orbit" mode
    void SetMissionPanelMode(bool bChoosing);
    FName MissionDestination = TEXT("Mars");
    bool bMissionPilot = true;

    UPROPERTY() TObjectPtr<UCanvasPanel> Root;
    UPROPERTY() TObjectPtr<UCanvasPanel> MarkerLayer;
    UPROPERTY() TArray<TObjectPtr<UTextBlock>> Markers;
    UPROPERTY() TObjectPtr<UTextBlock> DateText;
    UPROPERTY() TObjectPtr<UTextBlock> ScaleText;
    UPROPERTY() TObjectPtr<UTextBlock> PauseLabel;
    UPROPERTY() TObjectPtr<UTextBlock> RewindLabel;
    UPROPERTY() TObjectPtr<UTextBlock> LiveLabel;
    UPROPERTY() TObjectPtr<UBorder> SitePanel;
    UPROPERTY() TObjectPtr<UTextBlock> SiteTitle;
    UPROPERTY() TObjectPtr<UTextBlock> SiteText;
    UPROPERTY() TObjectPtr<UCanvasPanel> SiteLabelLayer;
    UPROPERTY() TArray<TObjectPtr<UTextBlock>> SiteLabels;
    UPROPERTY() TArray<TObjectPtr<UTextBlock>> SkyLabels;
    UPROPERTY() TObjectPtr<UTextBlock> SunPointer;
    UPROPERTY() TObjectPtr<UVerticalBox> BodyList;
    UPROPERTY() TArray<TObjectPtr<UAstroBodyButtonHandler>> BodyHandlers;
    UPROPERTY() TArray<TObjectPtr<UAstroToggleHandler>> ToggleHandlers;
    TArray<TPair<FName, TWeakObjectPtr<UTextBlock>>> BodyListLabels;
    FName BodyListBuiltFor = TEXT("<none>");
    bool bBodyListBuilt = false;

    // Orbits: each body's orbit relative to its parent (sim metres), refreshed now and then;
    // projected every frame into screen-space segments for NativePaint.
    struct FOrbitPath { int32 Body = INDEX_NONE; int32 Parent = INDEX_NONE; TArray<FAstroVector3d> Points; };
    TArray<FOrbitPath> OrbitPaths;
    double OrbitRefreshTimer = 0.0;
    struct FScreenLine { TArray<FVector2D> Points; FLinearColor Color; float Thickness = 1.0f; };
    TArray<FScreenLine> ScreenLines;
    UPROPERTY() TObjectPtr<UBorder> CaptionPanel;
    UPROPERTY() TObjectPtr<UTextBlock> CaptionTitle;
    UPROPERTY() TObjectPtr<UTextBlock> CaptionText;
    UPROPERTY() TObjectPtr<UTextBlock> CaptionFooter;
    bool bHasSiteZone = false;
    double SiteZoneHours = 0.0;
    UPROPERTY() TObjectPtr<UTextBlock> StatusText;
    UPROPERTY() TObjectPtr<UTextBlock> Reticle;
    UPROPERTY() TObjectPtr<UBorder> FactsPanel;
    UPROPERTY() TObjectPtr<UTextBlock> FactsTitle;
    UPROPERTY() TObjectPtr<UTextBlock> FactsSummary;
    UPROPERTY() TObjectPtr<UTextBlock> FactsStats;
    UPROPERTY() TObjectPtr<UTextBlock> ToastText;
    UPROPERTY() TObjectPtr<UTextBlock> TravelText;
    UPROPERTY() TObjectPtr<UProgressBar> TravelBar;
    UPROPERTY() TObjectPtr<UTextBlock> HelpText;

    const TMap<FName, FAstroBodyFactsRow>* Facts = nullptr;
    FName SelectedBody;
    float ToastRemaining = 0.0f;
    bool bCompact = false;
    bool bHelpVisible = false;
};
