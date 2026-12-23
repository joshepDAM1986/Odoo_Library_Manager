/** @odoo-module **/
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";

const YOUTUBE_VIDEO_ID = "rFZHOHl-L8A";
const YOUTUBE_IFRAME_ORIGIN = "https://www.youtube.com";
const YOUTUBE_MESSAGE_ORIGINS = [
    "https://www.youtube.com",
    "https://www.youtube-nocookie.com",
];
const LIBRARY_APP_XMLID = "library_manager.menu_library_root";
const LIBRARY_MUSIC_VOLUME_KEY = "library_manager.music_volume";
const DEFAULT_VOLUME = 50;
const YOUTUBE_ORIGIN = encodeURIComponent(window.location.origin);
const YOUTUBE_EMBED_URL =
    `https://www.youtube.com/embed/${YOUTUBE_VIDEO_ID}` +
    `?autoplay=1&mute=1&enablejsapi=1&playsinline=1` +
    `&controls=0&rel=0&modestbranding=1&origin=${YOUTUBE_ORIGIN}`;

// Envía un mensaje al canal del widget de YouTube.
function sendWidgetMessage(iframe, payload) {
    if (!iframe.contentWindow) {
        return;
    }
    iframe.contentWindow.postMessage(JSON.stringify(payload), YOUTUBE_IFRAME_ORIGIN);
}

// Envía un comando de reproducción al iframe de YouTube.
function sendPlayerCommand(iframe, func, args = []) {
    sendWidgetMessage(iframe, { event: "command", id: "library_music", func, args });
}

// Lee el estado del reproductor de los mensajes del widget de YouTube.
function getPlayerState(data) {
    const raw = data && data.info && typeof data.info === "object"
        ? data.info.playerState
        : data && data.info;
    if (raw === null || raw === undefined || raw === "") {
        return null;
    }
    const state = Number(raw);
    return Number.isFinite(state) ? state : null;
}

// Lee el estado de audio informado por el widget de YouTube.
function getPlayerAudio(data) {
    const info = data && data.info && typeof data.info === "object" ? data.info : null;
    if (!info) {
        return null;
    }
    const rawVolume = info.volume;
    return {
        muted: typeof info.muted === "boolean" ? info.muted : null,
        volume: rawVolume === null || rawVolume === undefined || rawVolume === ""
            ? null
            : Number(rawVolume),
    };
}

// Comprueba si la aplicación activa es Library Manager.
function isLibraryApp(env) {
    const app = env.services.menu.getCurrentApp();
    return Boolean(app && app.xmlid === LIBRARY_APP_XMLID);
}

// Recupera el volumen guardado por el usuario.
function getStoredVolume() {
    try {
        const value = Number(localStorage.getItem(LIBRARY_MUSIC_VOLUME_KEY));
        return Number.isFinite(value) && value >= 0 ? Math.min(100, value) : DEFAULT_VOLUME;
    } catch {
        return DEFAULT_VOLUME;
    }
}

// Guarda el volumen elegido para la próxima sesión.
function storeVolume(value) {
    try {
        localStorage.setItem(LIBRARY_MUSIC_VOLUME_KEY, String(value));
    } catch {
        // El volumen sigue funcionando aunque localStorage no esté disponible.
    }
}

export const libraryMusicService = {
    dependencies: ["menu"],
    // Crea el reproductor global y lo sincroniza con la app activa.
    start(env) {
        let playing = true;
        let muted = true;
        let volume = getStoredVolume();
        let hasPlayed = false;
        let lastPlayingAt = Date.now();
        let lastReloadAt = 0;

        const iframe = document.createElement("iframe");
        iframe.className = "o_library_music_iframe";
        iframe.src = YOUTUBE_EMBED_URL;
        iframe.title = _t("Library background music");
        iframe.allow = "autoplay; encrypted-media; picture-in-picture";
        iframe.setAttribute("allowfullscreen", "");
        iframe.tabIndex = -1;

        // Se registra como oyente del reproductor y aplica volumen y silencio guardados.
        iframe.addEventListener("load", () => {
            hasPlayed = true;
            sendWidgetMessage(iframe, { event: "listening", id: "library_music", channel: "widget" });
            sendPlayerCommand(iframe, "setVolume", [volume]);
            sendPlayerCommand(iframe, muted ? "mute" : "unMute");
            if (playing) {
                sendPlayerCommand(iframe, "playVideo");
            }
        });

        // Reafirma el volumen y el estado de silencio elegidos por el usuario.
        function syncAudio() {
            if (muted || volume === 0 || !playing) {
                return;
            }
            sendWidgetMessage(iframe, { event: "listening", id: "library_music", channel: "widget" });
            sendPlayerCommand(iframe, "setVolume", [volume]);
            sendPlayerCommand(iframe, "unMute");
        }

        const widget = document.createElement("div");
        widget.className = "o_library_music_widget";

        const muteButton = document.createElement("button");
        muteButton.type = "button";
        muteButton.className = "o_library_music_button fa fa-volume-up";

        widget.append(muteButton);
        document.body.append(iframe, widget);

        // Refleja el volumen exacto en el cono: 0% vacío y 100% completo.
        function updateVolumeDisplay() {
            muteButton.style.setProperty("--lm-music-fill", `${volume}%`);
            // Curva suave: muy bajos casi imperceptibles, 100% a tope.
            muteButton.style.setProperty("--lm-music-level", String(Math.pow(volume / 100, 1.35)));
        }

        // Actualiza iconos, títulos y accesibilidad del botón.
        function updateButtons() {
            const silent = muted || volume === 0;
            const audible = !silent && playing && isLibraryApp(env);
            widget.classList.toggle("o_library_music_active", !silent);
            widget.classList.toggle("o_library_music_playing", audible);
            const actionLabel = silent
                ? _t("Unmute background music")
                : _t("Mute background music");
            muteButton.title = `${actionLabel} · ${volume}%`;
            muteButton.setAttribute("aria-label", actionLabel);
        }

        // Aplica el volumen y activa el sonido al subir desde cero.
        function setVolume(value, revealSound = false) {
            volume = Math.max(0, Math.min(100, Math.round(value)));
            storeVolume(volume);
            updateVolumeDisplay();
            sendPlayerCommand(iframe, "setVolume", [volume]);
            if (volume === 0) {
                muted = true;
                sendPlayerCommand(iframe, "mute");
            } else if (revealSound && muted) {
                muted = false;
                sendPlayerCommand(iframe, "unMute");
            }
            updateButtons();
        }

        // Muestra u oculta el widget y ajusta la reproducción según la app.
        function syncApp() {
            const active = isLibraryApp(env);
            widget.classList.toggle("o_library_music_visible", active);
            if (active && !playing) {
                playing = true;
                lastPlayingAt = Date.now();
                lastReloadAt = Date.now();
                sendPlayerCommand(iframe, "playVideo");
            } else if (!active && playing) {
                playing = false;
                sendPlayerCommand(iframe, "pauseVideo");
            }
            updateButtons();
        }

        // Alterna entre silenciar y activar el sonido.
        muteButton.addEventListener("click", () => {
            if (volume === 0) {
                setVolume(DEFAULT_VOLUME, true);
                return;
            }
            muted = !muted;
            sendPlayerCommand(iframe, muted ? "mute" : "unMute");
            updateButtons();
        });

        // Sube o baja el volumen con la rueda del ratón.
        function onWheel(event) {
            event.preventDefault();
            const raiseVolume = event.deltaY < 0;
            setVolume(volume + (raiseVolume ? 5 : -5), raiseVolume);
        }
        widget.addEventListener("wheel", onWheel, { passive: false });

        // Vuelve al modo silenciado si el navegador bloquea el sonido y vigila el estado.
        function handlePlayerMessage(event) {
            if (!YOUTUBE_MESSAGE_ORIGINS.includes(event.origin)) {
                return;
            }
            let data;
            try {
                data = JSON.parse(event.data);
            } catch {
                return;
            }
            if (data.event === "onAutoplayBlocked") {
                muted = true;
                updateButtons();
                sendPlayerCommand(iframe, "mute");
                sendPlayerCommand(iframe, "playVideo");
                lastPlayingAt = Date.now();
                return;
            }
            const state = getPlayerState(data);
            if (state === 1 || state === 3) {
                lastPlayingAt = Date.now();
                hasPlayed = true;
            } else if (playing && (state === 2 || state === 0)) {
                sendPlayerCommand(iframe, "playVideo");
                if (state === 0) {
                    lastPlayingAt = 0;
                }
            }
            const audio = getPlayerAudio(data);
            const audioMismatch = audio && (
                audio.muted === true ||
                Number.isFinite(audio.volume) && Math.abs(audio.volume - volume) > 2
            );
            if (audioMismatch) {
                syncAudio();
            }
        }

        // Mantiene la intención de reproducción al ocultar y la reafirma al volver.
        function onVisibilityChange() {
            if (!playing) {
                return;
            }
            if (document.visibilityState !== "visible") {
                sendPlayerCommand(iframe, "playVideo");
                return;
            }
            sendWidgetMessage(iframe, { event: "listening", id: "library_music", channel: "widget" });
            sendPlayerCommand(iframe, "playVideo");
            syncAudio();
            lastPlayingAt = Date.now();
        }

        // Reafirma la reproducción al recuperar el foco sin cambiar de pestaña (p. ej. IDE).
        function onWindowFocus() {
            if (document.visibilityState === "visible") {
                onVisibilityChange();
            }
        }

        // Recarga el directo conservando volumen y estado de silencio.
        function reloadPlayer() {
            iframe.src = `${YOUTUBE_EMBED_URL}&_lm=${Date.now()}`;
            lastPlayingAt = Date.now();
            lastReloadAt = Date.now();
        }

        // Reanuda sin recargar en segundo plano; recarga solo si sigue parado con la pestaña visible.
        const watchdog = setInterval(() => {
            if (!playing || !hasPlayed) {
                return;
            }
            syncAudio();
            const silentFor = Date.now() - lastPlayingAt;
            if (silentFor < 45000) {
                return;
            }
            sendPlayerCommand(iframe, "playVideo");
            if (document.visibilityState === "visible" && silentFor > 90000 && Date.now() - lastReloadAt > 90000) {
                reloadPlayer();
            }
        }, 20000);

        updateVolumeDisplay();
        updateButtons();
        window.addEventListener("message", handlePlayerMessage);
        window.addEventListener("focus", onWindowFocus);
        window.addEventListener("pageshow", onWindowFocus);
        document.addEventListener("visibilitychange", onVisibilityChange);
        env.bus.addEventListener("MENUS:APP-CHANGED", syncApp);
        env.bus.addEventListener("WEB_CLIENT_READY", syncApp);
        syncApp();

        return {
            syncApp,
            stop() {
                clearInterval(watchdog);
                widget.removeEventListener("wheel", onWheel);
                window.removeEventListener("message", handlePlayerMessage);
                window.removeEventListener("focus", onWindowFocus);
                window.removeEventListener("pageshow", onWindowFocus);
                document.removeEventListener("visibilitychange", onVisibilityChange);
            },
        };
    },
};

registry.category("services").add("library_music", libraryMusicService);
