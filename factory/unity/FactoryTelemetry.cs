using System;
using System.IO;
using UnityEngine;

// Development builds only. Each application launch creates a fresh session.
public static class FactoryTelemetry
{
    private static readonly string Session = Guid.NewGuid().ToString("N");
    private static int sequence;

    public static void Mark(string name)
    {
        if (!Debug.isDebugBuild) return;
        if (name != "round_start" && name != "round_finish" && name != "round_replay" &&
            name != "reward_offered" && name != "reward_accepted" && name != "reward_granted" &&
            name != "ad_impression" && name != "ad_paid_test") return;
        try
        {
            var record = "{\"session\":\"" + Session + "\",\"sequence\":" +
                (++sequence).ToString(System.Globalization.CultureInfo.InvariantCulture) +
                ",\"time\":\"" + DateTime.UtcNow.ToString("o") + "\",\"name\":\"" + name + "\"}";
            File.AppendAllText(Path.Combine(Application.persistentDataPath, "factory-events.jsonl"),
                record + "\n");
        }
        catch (IOException) { Debug.LogWarning("Local event could not be recorded."); }
        catch (UnauthorizedAccessException) { Debug.LogWarning("Local event could not be recorded."); }
    }
}
