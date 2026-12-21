using System;
using GoogleMobileAds.Api;
using GoogleMobileAds.Ump.Api;

// This adapter intentionally accepts only Google's Android test placement.
public sealed class FactoryRewardedAds : IDisposable
{
    private const string TestUnit = "ca-app-pub-3940256099942544/5224354917";
    private RewardedAd ad;
    private bool initialized;
    private bool initializing;
    private bool loading;
    private bool disposed;
    private bool presenting;

    public bool Ready => !disposed && !presenting && ad != null && ad.CanShowAd();
    public bool PrivacyOptionsRequired =>
        ConsentInformation.PrivacyOptionsRequirementStatus == PrivacyOptionsRequirementStatus.Required;

    public void Initialize()
    {
        if (disposed || initialized || initializing) return;
        initializing = true;
        MobileAds.RaiseAdEventsOnUnityMainThread = true;
        ConsentInformation.Update(new ConsentRequestParameters(), error =>
        {
            if (disposed || error != null) { initializing = false; return; }
            ConsentForm.LoadAndShowConsentFormIfRequired(formError =>
            {
                initializing = false;
                if (disposed || formError != null || !ConsentInformation.CanRequestAds()) return;
                if (initialized) return;
                initialized = true;
                MobileAds.Initialize(_ => Load());
            });
        });
    }

    public void ShowPrivacyOptions()
    {
        if (!PrivacyOptionsRequired) return;
        ConsentForm.ShowPrivacyOptionsForm(error =>
        {
            if (error != null) UnityEngine.Debug.LogWarning("Privacy options unavailable: " + error.Message);
        });
    }

    public void Load()
    {
        if (disposed || !initialized || loading || !ConsentInformation.CanRequestAds()) return;
        loading = true;
        ad?.Destroy();
        ad = null;
        RewardedAd.Load(TestUnit, new AdRequest(), (loaded, error) =>
        {
            loading = false;
            if (disposed) { loaded?.Destroy(); return; }
            if (error != null || loaded == null) return;
            ad = loaded;
            ad.OnAdImpressionRecorded += () => FactoryTelemetry.Mark("ad_impression");
            ad.OnAdPaid += value => FactoryTelemetry.Mark("ad_paid_test");
            ad.OnAdFullScreenContentClosed += () => { presenting = false; Load(); };
            ad.OnAdFullScreenContentFailed += _ => { presenting = false; Load(); };
        });
    }

    public bool Show(Action grantReward)
    {
        if (!Ready || grantReward == null || !ConsentInformation.CanRequestAds()) return false;
        presenting = true;
        bool granted = false;
        FactoryTelemetry.Mark("reward_accepted");
        ad.Show(_ =>
        {
            if (disposed || granted) return;
            granted = true;
            FactoryTelemetry.Mark("reward_granted");
            grantReward();
        });
        return true;
    }

    public void Dispose()
    {
        disposed = true;
        ad?.Destroy();
        ad = null;
    }
}
