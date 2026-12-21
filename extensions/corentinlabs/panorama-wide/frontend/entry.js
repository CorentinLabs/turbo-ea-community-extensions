// Panorama for Turbo EA: registers one report page and one card control, and
// adds a larger view to core's reports.
// Plain ES modules, no build step. React, MUI and the core report parts come
// from window.TurboEA.sdk.

import { KEY } from "./key.js";
import { translate } from "./i18n.js";
import { PanoramaReport } from "./report.js";
import { CardViewSwitch } from "./cardview.js";
import { watchReports } from "./reports.js";

window.TurboEA.register(KEY, {
  key: KEY,
  sdkVersion: "1.48",
  routes: [
    {
      id: "map",
      path: `/ext/${KEY}/map`,
      label: translate("en", "title"),
      icon: "map",
      navGroup: "reports",
      permission: "reports.portfolio",
      component: PanoramaReport,
    },
  ],
  slots: [
    { slot: "card.detail.header", id: "card-view", order: 100, component: CardViewSwitch },
  ],
});

watchReports();
