// Field app and driver alerts in English and Hindi. Alerts arrive from the server as a key + params
// (docs/contracts/ws-events.md), so each device shows them in its own language.

import { useSyncExternalStore } from "react";

export type Lang = "en" | "hi";

const EN = {
  appTitle: "NER Field",
  tabReport: "Report",
  tabMine: "My reports",
  tabDriver: "Driver",
  online: "Online",
  offline: "Offline",
  simulateOffline: "Simulate offline",
  syncNow: "Sync now",
  queuedCount: "{n} waiting to send",
  allSent: "Everything sent",
  signIn: "Sign in",
  signOut: "Sign out",
  username: "Username",
  password: "Password",
  signInHint: "Field officers and drivers sign in once; reports then work without signal.",
  needsLogin: "Signed out. Your queued reports are safe; sign in to send them.",
  whatHappened: "What happened?",
  impact: "Road",
  photo: "Photo",
  takePhoto: "Take photo",
  retakePhoto: "Retake",
  location: "Location",
  useGps: "Use GPS",
  gpsWaiting: "Finding your position…",
  gpsFailed: "No GPS fix. Tap the map instead.",
  tapMap: "Tap the map to place the report",
  accuracy: "± {m} m",
  pickedOnMap: "Placed on the map",
  note: "Note (optional)",
  save: "Save report",
  saved: "Saved. It will be sent as soon as there is signal.",
  savedOnline: "Saved and sending…",
  needLocation: "Add a location first",
  noReports: "No reports yet.",
  storage: "Storage used: {used} of {quota}",
  "type.LANDSLIDE": "Landslide",
  "type.FLOOD": "Flooding",
  "type.WASHOUT": "Road washed out",
  "type.BRIDGE_DAMAGE": "Bridge damage",
  "type.ACCIDENT": "Accident / breakdown",
  "type.CLEARED": "Road clear again",
  "type.OTHER": "Other",
  "impact.BLOCKED": "Blocked",
  "impact.ONE_LANE": "One lane",
  "impact.OPEN": "Passable",
  "state.QUEUED": "Queued · will send when online",
  "state.SYNCING": "Sending…",
  "state.SYNCED": "Sent",
  "state.FAILED": "Not sent yet · will retry",
  "server.REPORTED": "Received · awaiting verification",
  "server.VERIFIED": "Verified · road status updated",
  "server.CLEARED": "Cleared",
  "server.DISMISSED": "Dismissed by control room",
  "server.superseded": "Received · newer information already exists",
  "server.offNetwork": "Received · not on a corridor road",
  "server.recorded": "Received",
  photoPending: "photo waiting",
  chooseTruck: "Choose your truck",
  noTrucks: "No trucks running. Start the demo scenario in the Control Tower.",
  noAlerts: "No alerts. Drive safely.",
  eta: "ETA",
  status: "Status",
  "trip.EN_ROUTE": "On route",
  "trip.REROUTED": "Rerouted",
  "trip.HOLDING": "Holding",
  "trip.PLANNED": "Waiting to start",
  "trip.ARRIVED": "Arrived",
  "alert.detour": "Road closed ahead at {section}. New route: {delta} min longer. ETA {eta}.",
  "alert.faster": "{section} is open again. Faster route: {saved} min saved. ETA {eta}.",
  "alert.resumed": "A road is open again. You can continue. ETA {eta}.",
  "alert.hold": "No open road to your destination. Wait near {near}.",
  hours: "{h} h {m} min",
  minutes: "{m} min",
};

const HI: Record<keyof typeof EN, string> = {
  appTitle: "NER फ़ील्ड",
  tabReport: "रिपोर्ट",
  tabMine: "मेरी रिपोर्टें",
  tabDriver: "चालक",
  online: "ऑनलाइन",
  offline: "ऑफ़लाइन",
  simulateOffline: "ऑफ़लाइन (डेमो)",
  syncNow: "अभी भेजें",
  queuedCount: "{n} भेजनी बाकी",
  allSent: "सब भेज दी गईं",
  signIn: "साइन इन",
  signOut: "साइन आउट",
  username: "यूज़रनेम",
  password: "पासवर्ड",
  signInHint: "फ़ील्ड अधिकारी और चालक एक बार साइन इन करें; उसके बाद रिपोर्ट बिना नेटवर्क के भी बनती है।",
  needsLogin: "साइन आउट हो गया। कतार की रिपोर्टें सुरक्षित हैं; भेजने के लिए साइन इन करें।",
  whatHappened: "क्या हुआ?",
  impact: "सड़क",
  photo: "फ़ोटो",
  takePhoto: "फ़ोटो लें",
  retakePhoto: "दोबारा लें",
  location: "स्थान",
  useGps: "GPS से स्थान",
  gpsWaiting: "आपका स्थान खोजा जा रहा है…",
  gpsFailed: "GPS नहीं मिला। नक्शे पर टैप करें।",
  tapMap: "रिपोर्ट का स्थान चुनने के लिए नक्शे पर टैप करें",
  accuracy: "± {m} मी",
  pickedOnMap: "नक्शे पर चुना गया",
  note: "टिप्पणी (वैकल्पिक)",
  save: "रिपोर्ट सहेजें",
  saved: "सहेजी गई। नेटवर्क मिलते ही भेज दी जाएगी।",
  savedOnline: "सहेजी गई, भेजी जा रही है…",
  needLocation: "पहले स्थान जोड़ें",
  noReports: "अभी कोई रिपोर्ट नहीं।",
  storage: "उपयोग की गई जगह: {used} / {quota}",
  "type.LANDSLIDE": "भूस्खलन",
  "type.FLOOD": "बाढ़",
  "type.WASHOUT": "सड़क बह गई",
  "type.BRIDGE_DAMAGE": "पुल क्षतिग्रस्त",
  "type.ACCIDENT": "दुर्घटना / खराबी",
  "type.CLEARED": "सड़क फिर से साफ़",
  "type.OTHER": "अन्य",
  "impact.BLOCKED": "बंद",
  "impact.ONE_LANE": "एक लेन",
  "impact.OPEN": "आवागमन संभव",
  "state.QUEUED": "कतार में · नेटवर्क मिलते ही भेजी जाएगी",
  "state.SYNCING": "भेजी जा रही है…",
  "state.SYNCED": "भेज दी गई",
  "state.FAILED": "अभी नहीं भेजी गई · फिर कोशिश होगी",
  "server.REPORTED": "मिल गई · पुष्टि की प्रतीक्षा",
  "server.VERIFIED": "पुष्टि हुई · सड़क की स्थिति अपडेट",
  "server.CLEARED": "साफ़ घोषित",
  "server.DISMISSED": "कंट्रोल रूम ने खारिज की",
  "server.superseded": "मिल गई · नई जानकारी पहले से मौजूद",
  "server.offNetwork": "मिल गई · कॉरिडोर सड़क पर नहीं",
  "server.recorded": "मिल गई",
  photoPending: "फ़ोटो बाकी",
  chooseTruck: "अपना ट्रक चुनें",
  noTrucks: "कोई ट्रक नहीं चल रहा। कंट्रोल टावर में डेमो शुरू करें।",
  noAlerts: "कोई चेतावनी नहीं। सुरक्षित चलाएँ।",
  eta: "पहुँचने का समय",
  status: "स्थिति",
  "trip.EN_ROUTE": "रास्ते में",
  "trip.REROUTED": "रास्ता बदला गया",
  "trip.HOLDING": "रुका हुआ",
  "trip.PLANNED": "शुरू होने की प्रतीक्षा",
  "trip.ARRIVED": "पहुँच गया",
  "alert.detour": "आगे {section} पर सड़क बंद है। नया रास्ता: {delta} मिनट अधिक। पहुँचने का समय: {eta}।",
  "alert.faster": "{section} फिर से खुल गया है। तेज़ रास्ता: {saved} मिनट की बचत। पहुँचने का समय: {eta}।",
  "alert.resumed": "सड़क फिर से खुल गई है। आप आगे बढ़ सकते हैं। पहुँचने का समय: {eta}।",
  "alert.hold": "आपके गंतव्य तक कोई खुली सड़क नहीं है। {near} के पास रुकें।",
  hours: "{h} घंटे {m} मिनट",
  minutes: "{m} मिनट",
};

export type Key = keyof typeof EN;
const DICTS: Record<Lang, Record<Key, string>> = { en: EN, hi: HI };
const LANG_KEY = "ner.field.lang";

let lang: Lang = (() => {
  try {
    return (localStorage.getItem(LANG_KEY) as Lang) || (navigator.language.startsWith("hi") ? "hi" : "en");
  } catch {
    return "en";
  }
})();
const listeners = new Set<() => void>();

export function setLang(next: Lang) {
  lang = next;
  try {
    localStorage.setItem(LANG_KEY, next);
  } catch {
    // ignore
  }
  document.documentElement.lang = next;
  listeners.forEach((l) => l());
}

export function useLang(): Lang {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => lang,
  );
}

export function t(key: Key | string, params: Record<string, string | number> = {}, l: Lang = lang): string {
  const template = (DICTS[l] as Record<string, string>)[key] ?? (EN as Record<string, string>)[key] ?? key;
  return template.replace(/\{(\w+)\}/g, (_, k) => (params[k] ?? `{${k}}`).toString());
}

export function duration(minutes: number, l: Lang = lang): string {
  const m = Math.max(0, Math.round(minutes));
  return m >= 60 ? t("hours", { h: Math.floor(m / 60), m: m % 60 }, l) : t("minutes", { m }, l);
}
