/* Vancouver, WA transit map.
   Data: Clark County GIS public MapServer services (C-TRAN routes and stops,
   reproduced with permission from C-TRAN). No API key or token required.
   Basemap: OpenStreetMap tiles via WebTileLayer, so no Esri basemap key is needed. */
require([
  "esri/Map",
  "esri/views/MapView",
  "esri/layers/FeatureLayer",
  "esri/layers/WebTileLayer",
  "esri/Basemap"
], function (Map, MapView, FeatureLayer, WebTileLayer, Basemap) {

  var ROUTES_URL = "https://gis.clark.wa.gov/arcgisfed/rest/services/ClarkView_Public/CTranRoutes/MapServer/0";
  var STOPS_URL = "https://gis.clark.wa.gov/arcgisfed/rest/services/ClarkView_Public/CTRANBusStops/MapServer/0";

  // One color per route, cycled from a colorblind-aware categorical palette.
  var PALETTE = ["#1b9e77", "#d95f02", "#7570b3", "#e7298a", "#66a61e",
                 "#e6ab02", "#a6761d", "#1f78b4", "#b03a2e", "#2c5240",
                 "#8e44ad", "#c98a3d", "#148f77", "#935116", "#4d5656"];
  var ROUTES = ["002","006","007","009","012","019","025","030","031","032",
                "034","041","047","048","050","051","060","065","067","071",
                "072","074","078","080","092","105","106","164","190"];

  var routeInfos = ROUTES.map(function (abbr, i) {
    var isVine = (abbr === "050" || abbr === "051");
    return {
      value: abbr,
      symbol: {
        type: "simple-line",
        color: isVine ? (abbr === "050" ? "#1e8449" : "#b03a2e") : PALETTE[i % PALETTE.length],
        width: isVine ? 3.5 : 2.2,
        cap: "round",
        join: "round"
      }
    };
  });
  var routeColorRenderer = {
    type: "unique-value",
    field: "LineAbbr",
    defaultSymbol: { type: "simple-line", color: "#2c5240", width: 2 },
    uniqueValueInfos: routeInfos
  };

  // Frequency classes from C-TRAN GTFS (route-stats.json, computed by
  // tools/compute_route_stats.py). Class is by typical weekday headway:
  // midday, or peak for peak-only routes.
  var FREQ_STYLE = {
    frequent:   { color: "#0b6e4f", width: 4.5 },
    moderate:   { color: "#3a86c8", width: 3 },
    hourly:     { color: "#c98a3d", width: 2.2 },
    infrequent: { color: "#9a8f7a", width: 1.8, style: "dash" }
  };
  var routeStats = {};  // LineAbbr -> stats, filled from route-stats.json

  function frequencyRenderer() {
    return {
      type: "unique-value",
      field: "LineAbbr",
      defaultSymbol: { type: "simple-line", color: "#9a8f7a", width: 1.8, style: "dash" },
      uniqueValueInfos: ROUTES.map(function (abbr) {
        var s = routeStats[abbr];
        var style = FREQ_STYLE[s ? s.frequencyClass : "infrequent"];
        return {
          value: abbr,
          symbol: {
            type: "simple-line",
            color: style.color,
            width: style.width,
            style: style.style || "solid",
            cap: "round",
            join: "round"
          }
        };
      })
    };
  }

  function formatHeadway(min) {
    if (min === null || min === undefined) return "no regular service";
    if (min > 90) return "about every " + Math.round(min / 60 * 2) / 2 + " hours";
    return "every " + min + " min";
  }

  function routePopupContent(feature) {
    var a = feature.graphic.attributes;
    var s = routeStats[a.LineAbbr];
    if (!s) return "C-TRAN route " + a.LineAbbr + ", " + a.LineName + ".";
    var rows = [
      ["Weekday trips (both directions)", s.weekdayTrips],
      ["Peak headway", formatHeadway(s.peakHeadwayMin)],
      ["Midday headway", formatHeadway(s.middayHeadwayMin)],
      ["Service span", s.spanStart + " to " + s.spanEnd],
      ["End-to-end travel time", "about " + s.endToEndMin + " min"]
    ];
    var html = "<table class=\"popup-stats\">";
    rows.forEach(function (r) {
      html += "<tr><td>" + r[0] + "</td><td><strong>" + r[1] + "</strong></td></tr>";
    });
    html += "</table><p class=\"fine\">Typical weekday, from C-TRAN GTFS schedule data. Headways are median gaps between departures at the terminal.</p>";
    return html;
  }

  var routesLayer = new FeatureLayer({
    url: ROUTES_URL,
    title: "C-TRAN routes",
    outFields: ["LineAbbr", "LineName"],
    renderer: routeColorRenderer,
    popupTemplate: {
      title: "Route {LineAbbr}: {LineName}",
      content: routePopupContent
    }
  });

  var stopsLayer = new FeatureLayer({
    url: STOPS_URL,
    title: "C-TRAN stops",
    outFields: ["StopName", "StopType", "StopId"],
    minScale: 250000,
    renderer: {
      type: "unique-value",
      field: "StopType",
      defaultSymbol: {
        type: "simple-marker", style: "circle", size: 5,
        color: "#ffffff", outline: { color: "#2c5240", width: 1.2 }
      },
      uniqueValueInfos: [
        { value: "Bus Stop", symbol: {
            type: "simple-marker", style: "circle", size: 5,
            color: "#ffffff", outline: { color: "#2c5240", width: 1.2 } } },
        { value: "Transit Center", symbol: {
            type: "simple-marker", style: "circle", size: 10,
            color: "#c98a3d", outline: { color: "#1e3a2f", width: 1.6 } } },
        { value: "Park & Ride", symbol: {
            type: "simple-marker", style: "circle", size: 9,
            color: "#c98a3d", outline: { color: "#1e3a2f", width: 1.6 } } }
      ]
    },
    popupTemplate: {
      title: "{StopName}",
      content: "{StopType} · Stop ID {StopId}"
    }
  });

  var basemap = new Basemap({
    baseLayers: [new WebTileLayer({
      urlTemplate: "https://{subDomain}.tile.openstreetmap.org/{level}/{col}/{row}.png",
      subDomains: ["a", "b", "c"],
      copyright: "© OpenStreetMap contributors"
    })],
    title: "OpenStreetMap"
  });

  var map = new Map({ basemap: basemap, layers: [routesLayer, stopsLayer] });

  var HOME = { center: [-122.63, 45.66], zoom: 11 };
  var view = new MapView({
    container: "viewDiv",
    map: map,
    center: HOME.center,
    zoom: HOME.zoom,
    popup: { dockEnabled: false }
  });

  // Layer toggles
  document.getElementById("toggle-routes").addEventListener("change", function (e) {
    routesLayer.visible = e.target.checked;
  });
  document.getElementById("toggle-stops").addEventListener("change", function (e) {
    stopsLayer.visible = e.target.checked;
  });
  // Frequency coloring is on by default once stats load; the toggle
  // switches back to one color per route. Legends swap to match.
  var freqToggle = document.getElementById("toggle-frequency");
  function applyColorMode() {
    var byFreq = freqToggle.checked && Object.keys(routeStats).length > 0;
    routesLayer.renderer = byFreq ? frequencyRenderer() : routeColorRenderer;
    document.getElementById("legend-frequency").hidden = !byFreq;
    document.getElementById("legend-routes").hidden = byFreq;
  }
  freqToggle.addEventListener("change", applyColorMode);
  fetch("route-stats.json").then(function (r) { return r.json(); })
    .then(function (data) {
      routeStats = data.routes || {};
      applyColorMode();
    }).catch(function () { /* keep route colors if stats fail to load */ });

  // Vine highlight: dim every other route via a definition expression swap.
  document.getElementById("toggle-vine").addEventListener("change", function (e) {
    var select = document.getElementById("route-filter");
    if (e.target.checked) {
      select.value = "";
      routesLayer.definitionExpression = "LineAbbr IN ('050','051')";
    } else {
      routesLayer.definitionExpression = null;
    }
  });

  // Route filter, populated from the live service so names stay current.
  var select = document.getElementById("route-filter");
  routesLayer.queryFeatures({
    where: "1=1",
    outFields: ["LineAbbr", "LineName"],
    returnGeometry: false,
    orderByFields: ["LineAbbr"]
  }).then(function (result) {
    result.features.forEach(function (f) {
      var a = f.attributes;
      var opt = document.createElement("option");
      opt.value = a.LineAbbr;
      opt.textContent = "Route " + a.LineAbbr.replace(/^0+/, "") + ": " + a.LineName;
      select.appendChild(opt);
    });
    document.getElementById("stat-routes").textContent = result.features.length;
  }).catch(function () { /* keep the verified fallback count in the page */ });

  stopsLayer.queryFeatureCount({ where: "1=1" }).then(function (count) {
    document.getElementById("stat-stops").textContent = count;
  }).catch(function () { /* keep the verified fallback count in the page */ });

  select.addEventListener("change", function (e) {
    document.getElementById("toggle-vine").checked = false;
    if (!e.target.value) {
      routesLayer.definitionExpression = null;
      return;
    }
    routesLayer.definitionExpression = "LineAbbr = '" + e.target.value + "'";
    routesLayer.queryExtent({
      where: routesLayer.definitionExpression
    }).then(function (result) {
      if (result.extent) view.goTo(result.extent.expand(1.15));
    });
  });

  document.getElementById("reset").addEventListener("click", function () {
    select.value = "";
    document.getElementById("toggle-vine").checked = false;
    document.getElementById("toggle-routes").checked = true;
    document.getElementById("toggle-stops").checked = true;
    freqToggle.checked = true;
    applyColorMode();
    routesLayer.visible = true;
    stopsLayer.visible = true;
    routesLayer.definitionExpression = null;
    view.goTo(HOME);
  });
});
