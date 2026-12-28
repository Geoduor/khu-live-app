import { useState, useEffect, useCallback, useRef } from "react";
import api from "../api";

/**
 * usePushNotifications — handles the full Web Push subscribe flow:
 *   1. Fetch the VAPID public key from our backend
 *   2. Ask the browser for notification permission
 *   3. Subscribe via the service worker's PushManager
 *   4. Send the subscription to our backend to store
 *
 * This is the same flow used by any real PWA (Twitter/X, Instagram web,
 * FotMob web) — no native app store needed for push to work.
 */

function urlBase64ToUint8Array(base64String) {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

/** follows(): what this phone follows, as useFavorites.js gives it to the server. */
export function usePushNotifications(follows) {
  const followsRef = useRef(follows);
  followsRef.current = follows;
  const [permission, setPermission] = useState(
    typeof Notification !== "undefined" ? Notification.permission : "unsupported"
  );
  const [isSubscribed, setIsSubscribed] = useState(false);
  const [loading, setLoading] = useState(false);
  // Drawn on the server (entry-server.jsx) the bell is there, as on nearly every phone that opens the app.
  const [supported] = useState(
    typeof window === "undefined" || ("serviceWorker" in navigator && "PushManager" in window && typeof Notification !== "undefined")
  );

  // ── Allowed or blocked meanwhile in the phone's settings? ──
  useEffect(() => {
    const look = () => { if (typeof Notification !== "undefined") setPermission(Notification.permission); };
    document.addEventListener("visibilitychange", look);
    return () => document.removeEventListener("visibilitychange", look);
  }, []);

  // ── Check existing subscription on mount ──
  useEffect(() => {
    if (!supported) return;
    navigator.serviceWorker.ready.then((reg) => {
      reg.pushManager.getSubscription().then((sub) => {
        setIsSubscribed(!!sub);
        // The backend keeps subscriptions on a disk that is wiped whenever
        // the free server restarts, while this browser still holds its
        // subscription — so alerts would silently stop. Re-register it
        // (a harmless upsert) every time the app opens.
        if (sub) {
          api.post("/api/push/subscribe", { ...sub.toJSON(), ...followsRef.current() })
            .catch(() => {});
        }
      });
    }).catch(() => {});
  }, [supported]);

  // Call it straight from a tap: phones only ask for permission then.
  const subscribe = useCallback(async () => {
    if (!supported) return { success: false, reason: "Push notifications not supported in this browser" };

    setLoading(true);
    try {
      const perm = await Notification.requestPermission();
      setPermission(perm);
      if (perm !== "granted") {
        setLoading(false);
        return { success: false, reason: "Permission denied" };
      }

      const { data } = await api.get("/api/push/vapid-public-key");
      const applicationServerKey = urlBase64ToUint8Array(data.publicKey);

      const reg = await navigator.serviceWorker.ready;
      const subscription = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey,
      });

      // What is followed already goes along, so the very first alert is about the right clubs and matches.
      await api.post("/api/push/subscribe", { ...subscription.toJSON(), ...followsRef.current() });

      setIsSubscribed(true);
      setLoading(false);
      return { success: true };
    } catch (err) {
      console.error("Push subscribe failed:", err);
      setLoading(false);
      return { success: false, reason: err.message };
    }
  }, [supported]);

  const unsubscribe = useCallback(async () => {
    setLoading(true);
    try {
      const reg = await navigator.serviceWorker.ready;
      const subscription = await reg.pushManager.getSubscription();
      if (subscription) {
        await api.post("/api/push/unsubscribe", { endpoint: subscription.endpoint });
        await subscription.unsubscribe();
      }
      setIsSubscribed(false);
    } catch (err) {
      console.error("Push unsubscribe failed:", err);
    }
    setLoading(false);
  }, []);

  return { supported, permission, isSubscribed, loading, subscribe, unsubscribe };
}
