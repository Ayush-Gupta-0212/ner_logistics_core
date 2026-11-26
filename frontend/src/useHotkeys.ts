import { useEffect } from "react";

import { scenarioAction } from "./components/ScenarioBar";
import { useStore } from "./store";

// Presenter keys: N next step, R reset, 1/2/3 camera bookmarks, T 3D terrain, K risk layer,
// P projector theme, H hide panels, ? help, Esc clear selection / close help.
export function useHotkeys() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (e.ctrlKey || e.metaKey || e.altKey || ["INPUT", "TEXTAREA"].includes(target.tagName)) return;
      // A focused dropdown (e.g. after using the route planner) would otherwise eat N/R as type-ahead.
      if (target.tagName === "SELECT") {
        if (!"nrtkpha?".includes(e.key.toLowerCase())) return;
        target.blur();
      }
      const s = useStore.getState();
      const key = e.key.toLowerCase();
      if (key === "n" && s.scenario) void scenarioAction(s.scenario.name, "step");
      else if (key === "r" && s.scenario) void scenarioAction(s.scenario.name, "reset");
      else if (["1", "2", "3"].includes(key)) {
        const views = Object.values(s.scenario?.cameras ?? {});
        const view = views[Number(key) - 1];
        if (view) s.flyTo(view);
        else if (key === "1") s.set({ corridor: s.corridor }); // refit happens on corridor change only; harmless
      } else if (key === "t") s.set({ terrain3d: !s.terrain3d });
      else if (key === "k") s.set({ riskLayer: !s.riskLayer });
      else if (key === "a") s.set({ accessLayer: !s.accessLayer });
      else if (key === "p") s.set({ projector: !s.projector });
      else if (key === "h") s.set({ hudHidden: !s.hudHidden });
      else if (key === "?" || (key === "/" && e.shiftKey)) s.set({ helpOpen: !s.helpOpen });
      else if (key === "escape") (s.helpOpen ? s.set({ helpOpen: false }) : s.select(null));
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}
