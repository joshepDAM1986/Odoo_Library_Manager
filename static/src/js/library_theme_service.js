/** @odoo-module **/

import { registry } from "@web/core/registry";

export const LIBRARY_THEMES = [
    { id: "editorial", label: "Editorial", icon: "fa-book" },
    { id: "ocean", label: "Ocean", icon: "fa-tint" },
    { id: "desert", label: "Desert", icon: "fa-sun-o" },
    { id: "forest", label: "Forest", icon: "fa-leaf" },
];

export const LIBRARY_THEME_STORAGE_KEY = "library_manager.theme";
export const LIBRARY_THEME_DEFAULT = "editorial";
export const LIBRARY_THEME_CLASSES = LIBRARY_THEMES.map((t) => `o_library_theme_${t.id}`);

export function getStoredLibraryTheme() {
    try {
        const value = localStorage.getItem(LIBRARY_THEME_STORAGE_KEY);
        if (value === "midnight") {
            return "desert";
        }
        return LIBRARY_THEMES.some((t) => t.id === value) ? value : LIBRARY_THEME_DEFAULT;
    } catch {
        return LIBRARY_THEME_DEFAULT;
    }
}

export function applyLibraryTheme(themeId) {
    const requested = themeId === "midnight" ? "desert" : themeId;
    const theme = LIBRARY_THEMES.some((t) => t.id === requested) ? requested : LIBRARY_THEME_DEFAULT;
    const body = document.body;
    body.classList.remove(...LIBRARY_THEME_CLASSES);
    body.classList.add(`o_library_theme_${theme}`);
    try {
        localStorage.setItem(LIBRARY_THEME_STORAGE_KEY, theme);
    } catch {
        // Ignore storage errors (private mode/quota).
    }
    return theme;
}

export const libraryThemeService = {
    start() {
        applyLibraryTheme(getStoredLibraryTheme());
        return {
            themes: LIBRARY_THEMES,
            getTheme: getStoredLibraryTheme,
            applyTheme: applyLibraryTheme,
        };
    },
};

// Apply the saved theme on every backend load, not only when the dashboard is
// opened. Services are lazy in Odoo, so this cannot rely on service.start().
function bootstrapLibraryTheme() {
    applyLibraryTheme(getStoredLibraryTheme());
}
if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootstrapLibraryTheme, { once: true });
} else {
    bootstrapLibraryTheme();
}

registry.category("services").add("library_theme", libraryThemeService);
