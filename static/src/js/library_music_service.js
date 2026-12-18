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

        const iframe = document.createElement("iframe");
        iframe.className = "o_library_music_iframe";
        iframe.src = YOUTUBE_EMBED_URL;
        iframe.title = _t("Library background music");
        iframe.allow = "autoplay; encrypted-media; picture-in-picture";
        iframe.setAttribute("allowfullscreen", "");
        iframe.tabIndex = -1;

        // Se registra como oyente del reproductor y aplica el volumen guardado.
        iframe.addEventListener("load", () => {
            sendWidgetMessage(iframe, { event: "listening", id: "library_music", channel: "widget" });
            sendPlayerCommand(iframe, "setVolume", [volume]);
        });

        const widget = document.createElement("div");
        widget.className = "o_library_music_widget";

        const muteButton = document.createElement("button");
        muteButton.type = "button";
        muteButton.className = "o_library_music_button fa";

        widget.append(muteButton);
        document.body.append(iframe, widget);

        // Refleja el volumen en el relleno circular del botón.
        function updateVolumeDisplay() {
            muteButton.style.setProperty("--lm-music-fill", `${volume}%`);
            muteButton.classList.toggle("o_library_music_filled", volume >= 60);
        }

        // Actualiza iconos, títulos y accesibilidad del botón.
        function updateButtons() {
            const silent = muted || volume === 0;
            const actionLabel = silent
                ? _t("Unmute background music")
                : _t("Mute background music");
            muteButton.classList.toggle("fa-volume-off", silent);
            muteButton.classList.toggle("fa-volume-up", !silent);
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

        // Vuelve al modo silenciado si el navegador bloquea el sonido manual.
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
            if (data.event !== "onAutoplayBlocked") {
                return;
            }
            muted = true;
            updateButtons();
            sendPlayerCommand(iframe, "mute");
            sendPlayerCommand(iframe, "playVideo");
        }

        updateVolumeDisplay();
        updateButtons();
        window.addEventListener("message", handlePlayerMessage);
        env.bus.addEventListener("MENUS:APP-CHANGED", syncApp);
        env.bus.addEventListener("WEB_CLIENT_READY", syncApp);
        syncApp();

        return {
            syncApp,
            stop() {
                widget.removeEventListener("wheel", onWheel);
                window.removeEventListener("message", handlePlayerMessage);
            },
        };
    },
};

registry.category("services").add("library_music", libraryMusicService);
