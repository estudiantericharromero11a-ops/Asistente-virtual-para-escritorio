"""HTML y tema visual de la ventana musical."""

from collections.abc import Mapping

from modules.interface.theme import PALETTES, validate_color

__all__ = ["_normalize_player_theme", "_render_player_html"]

_DEFAULT_PLAYER_THEME = PALETTES["Cielo"]
_PLAYER_THEME_KEYS = (
    "text",
    "background",
    "primary",
    "primary_dark",
    "muted",
    "on_primary",
    "surface",
    "surface_alt",
)

_PLAYER_HTML = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>THANIA | Música</title>
<style>
:root {
  --text-color: __TEXT_COLOR__;
  --background-color: __BACKGROUND_COLOR__;
  --primary-color: __PRIMARY_COLOR__;
  --primary-dark-color: __PRIMARY_DARK_COLOR__;
  --muted-color: __MUTED_COLOR__;
  --on-primary-color: __ON_PRIMARY_COLOR__;
  --surface-color: __SURFACE_COLOR__;
  --surface-alt-color: __SURFACE_ALT_COLOR__;
}
* { box-sizing: border-box; }
body {
  margin: 0; padding: 14px; color: var(--text-color);
  background: var(--background-color);
  font: 14px "Segoe UI", sans-serif;
}
header { min-height: 48px; display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.brand { color: var(--primary-color); font-size: 10px; font-weight: 700; letter-spacing: 2px; }
#title { display: block; max-width: 360px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.actions { display: flex; flex: 0 0 auto; gap: 6px; }
button { border: 0; border-radius: 7px; padding: 8px 11px; color: var(--on-primary-color); background: var(--primary-color); font: inherit; font-size: 12px; cursor: pointer; }
button:hover { background: var(--primary-dark-color); }
#watchButton { color: var(--text-color); background: var(--surface-alt-color); }
#watchButton:hover { background: var(--surface-color); }
#playerView[hidden], #searchView[hidden] { display: none; }
#player { width: 100%; aspect-ratio: 16 / 9; overflow: hidden; border-radius: 9px; }
#player iframe { width: 100%; height: 100%; }
#playerContainer { position: relative; }
#playerStatus {
  position: absolute; inset: 0; z-index: 1; display: grid;
  place-items: center; padding: 18px; color: var(--muted-color);
  background: var(--background-color); text-align: center;
}
#playerStatus[hidden] { display: none; }
footer { padding-top: 9px; color: var(--muted-color); font-size: 11px; }
#searchView { height: calc(100vh - 86px); overflow: auto; }
#searchView h2 { margin: 8px 0 12px; font-size: 15px; }
#results { display: flex; flex-direction: column; gap: 8px; }
.result { display: flex; align-items: center; gap: 10px; width: 100%; padding: 7px; color: var(--text-color); background: var(--surface-color); text-align: left; }
.result:hover { background: var(--surface-alt-color); }
.result img { width: 104px; height: 59px; flex: 0 0 auto; border-radius: 5px; object-fit: cover; }
.result span { overflow: hidden; text-overflow: ellipsis; }
</style>
</head>
<body>
<header>
  <div><span class="brand">THANIA · YOUTUBE</span><strong id="title">Buscando…</strong></div>
  <div class="actions">
    <button id="watchButton" type="button">Abrir en YouTube</button>
    <button id="modeButton" type="button">Buscar resultados</button>
  </div>
</header>
<section id="searchView" hidden>
  <h2 id="queryTitle">Resultados</h2>
  <div id="results"></div>
  <footer>Búsqueda y resultados proporcionados por YouTube Data API.</footer>
</section>
<section id="playerView">
  <div id="playerContainer">
    <div id="playerStatus" role="status">Conectando con YouTube…</div>
    <div id="player"></div>
  </div>
  <footer>
    Controles y recomendaciones de YouTube. Si hay restricción de edad,
    abre el video e inicia sesión para completar la verificación oficial.
  </footer>
</section>
<script>
let player = null;
let currentVideoId = "";
let currentMode = "player";
let lastSearchSnapshot = "";
let queuedCommands = [];
let playerReady = false;
let watchNavigationStarted = false;
let currentStartSeconds = 0;
let iframeApiReady = false;
let iframeApiTimeout = null;

function setPlayerStatus(message) {
  const status = document.getElementById("playerStatus");
  status.textContent = message;
  status.hidden = !message;
}

function navigateToWatchPage(url) {
  if (typeof url !== "string" || watchNavigationStarted) return;
  const parsedUrl = new URL(url);
  if (parsedUrl.origin !== "https://www.youtube.com") return;
  watchNavigationStarted = true;
  window.location.assign(parsedUrl.href);
}

function applyCommand(command) {
  if (!playerReady || !player) {
    queuedCommands.push(command);
    return;
  }
  if (command === "pause") player.pauseVideo();
  else if (command === "resume") player.playVideo();
  else if (command === "stop") player.stopVideo();
  else if (command.startsWith("volume:")) {
    player.setVolume(Number(command.slice(7)));
  }
}

function receiveState(state) {
  applyTheme(state.theme || {});
  navigateToWatchPage(state.watch_url);
  currentMode = state.mode || "player";
  const searching = currentMode === "search";
  document.getElementById("searchView").hidden = !searching;
  document.getElementById("playerView").hidden = searching;
  document.getElementById("title").textContent = searching
    ? (state.query || "Buscar en YouTube")
    : (state.title || "YouTube");
  document.getElementById("queryTitle").textContent =
    "Resultados para «" + (state.query || "") + "»";
  document.getElementById("modeButton").textContent =
    searching ? "Volver al reproductor" : "Buscar resultados";
  renderSearchResults(state);
  if (state.video_id) {
    const videoChanged = state.video_id !== currentVideoId;
    currentVideoId = state.video_id;
    currentStartSeconds = Number(state.start_seconds || 0);
    if (videoChanged && playerReady) {
      setPlayerStatus("Cargando video de YouTube…");
      player.loadVideoById({
        videoId: currentVideoId,
        startSeconds: currentStartSeconds
      });
    }
  }
  for (const command of state.commands || []) applyCommand(command);
}

function renderSearchResults(state) {
  const results = state.results || [];
  const snapshot = JSON.stringify([state.query, results]);
  if (snapshot === lastSearchSnapshot) return;
  lastSearchSnapshot = snapshot;
  const container = document.getElementById("results");
  container.replaceChildren();
  for (const result of results) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "result";
    const thumbnail = document.createElement("img");
    thumbnail.src = "https://i.ytimg.com/vi/" +
      encodeURIComponent(result.video_id) + "/mqdefault.jpg";
    thumbnail.alt = "";
    const title = document.createElement("span");
    title.textContent = result.title;
    item.append(thumbnail, title);
    item.addEventListener("click", function() {
      fetch("/select?video_id=" + encodeURIComponent(result.video_id))
        .catch(function() {});
    });
    container.appendChild(item);
  }
}

function applyTheme(colors) {
  const variables = {
    text: "--text-color",
    background: "--background-color",
    primary: "--primary-color",
    primary_dark: "--primary-dark-color",
    muted: "--muted-color",
    on_primary: "--on-primary-color",
    surface: "--surface-color",
    surface_alt: "--surface-alt-color"
  };
  for (const [key, variable] of Object.entries(variables)) {
    if (typeof colors[key] === "string") {
      document.documentElement.style.setProperty(variable, colors[key]);
    }
  }
}

async function pollState() {
  try {
    const response = await fetch("/state", {cache: "no-store"});
    if (response.ok) receiveState(await response.json());
  } catch (_) {}
}

async function loadInitialState() {
  try {
    const response = await fetch("/initial", {cache: "no-store"});
    if (!response.ok) {
      throw new Error("El reproductor local respondió con un error.");
    }
    const initial = await response.json();
    receiveState(initial);
    return initial;
  } catch (error) {
    document.getElementById("title").textContent =
      "No se pudo cargar la música";
    const detail = error instanceof Error ? error.message : String(error);
    setPlayerStatus(
      "No se pudo conectar con el reproductor local de THANIA: " + detail
    );
    return null;
  }
}

const initialStatePromise = loadInitialState();
pollState();
setInterval(pollState, 700);

document.getElementById("modeButton").addEventListener("click", function() {
  const mode = currentMode === "search" ? "player" : "search";
  fetch("/view?mode=" + mode).catch(function() {});
});

document.getElementById("watchButton").addEventListener("click", function() {
  if (!currentVideoId) return;
  fetch("/watch?video_id=" + encodeURIComponent(currentVideoId))
    .then(function(response) { return response.json(); })
    .then(function(result) { navigateToWatchPage(result.url); })
    .catch(function() {});
});

window.onYouTubeIframeAPIReady = async function() {
  iframeApiReady = true;
  if (iframeApiTimeout !== null) clearTimeout(iframeApiTimeout);
  const initial = await initialStatePromise;
  if (!initial) return;
  if (initial.watch_url) {
    navigateToWatchPage(initial.watch_url);
    return;
  }
  player = new YT.Player("player", {
    width: "100%",
    height: "100%",
    videoId: currentVideoId,
    playerVars: {
      autoplay: currentMode === "player" ? 1 : 0,
      start: currentStartSeconds,
      controls: 1,
      rel: 1,
      playsinline: 1,
      origin: window.location.origin
    },
    events: {
      onReady: function() {
        playerReady = true;
        setPlayerStatus("");
        document.getElementById("playerView").hidden =
          currentMode === "search";
        if (currentMode === "player") player.playVideo();
        for (const command of queuedCommands) applyCommand(command);
        queuedCommands = [];
      },
      onError: function(event) {
        const message = [101, 150, 153].includes(event.data)
          ? "YouTube bloqueó la reproducción integrada. Pulsa «Abrir en YouTube»."
          : "YouTube no pudo cargar este video. Pulsa «Abrir en YouTube» o prueba otro resultado.";
        setPlayerStatus(message);
        const parameters = new URLSearchParams({
          video_id: currentVideoId,
          code: String(event.data)
        });
        fetch("/error?" + parameters.toString()).catch(function() {});
      },
      onStateChange: function(event) {
        if (event.data === YT.PlayerState.PLAYING) {
          setPlayerStatus("");
          return;
        }
        if (event.data !== YT.PlayerState.ENDED) return;
        const endedVideoId = event.target.getVideoData().video_id;
        if (!endedVideoId) return;
        fetch("/ended?video_id=" + encodeURIComponent(endedVideoId))
          .catch(function() {});
      }
    }
  });
};

const tag = document.createElement("script");
tag.src = "https://www.youtube.com/iframe_api";
tag.onerror = function() {
  setPlayerStatus(
    "No se pudo cargar el reproductor de YouTube. Comprueba la conexión " +
    "a Internet o pulsa «Abrir en YouTube»."
  );
};
iframeApiTimeout = setTimeout(function() {
  if (!iframeApiReady) {
    setPlayerStatus(
      "YouTube está tardando en responder. Comprueba la conexión o pulsa " +
      "«Abrir en YouTube»."
    );
  }
}, 12000);
document.head.appendChild(tag);
</script>
</body>
</html>"""


def _normalize_player_theme(
    colors: Mapping[str, str] | None,
) -> dict[str, str]:
    if colors is not None and not isinstance(colors, Mapping):
        raise TypeError("Los colores del tema deben ser un mapeo.")
    source = _DEFAULT_PLAYER_THEME if colors is None else colors
    try:
        return {
            key: validate_color(source[key])
            for key in _PLAYER_THEME_KEYS
        }
    except KeyError as error:
        raise ValueError(
            f"Falta el color requerido para el reproductor: {error.args[0]}."
        ) from error


def _render_player_html(
    colors: Mapping[str, str] | None = None,
) -> str:
    html = _PLAYER_HTML
    theme = _normalize_player_theme(colors)
    for token, color_name in (
        ("__TEXT_COLOR__", "text"),
        ("__BACKGROUND_COLOR__", "background"),
        ("__PRIMARY_COLOR__", "primary"),
        ("__PRIMARY_DARK_COLOR__", "primary_dark"),
        ("__MUTED_COLOR__", "muted"),
        ("__ON_PRIMARY_COLOR__", "on_primary"),
        ("__SURFACE_COLOR__", "surface"),
        ("__SURFACE_ALT_COLOR__", "surface_alt"),
    ):
        html = html.replace(
            token,
            theme[color_name],
        )
    return html
