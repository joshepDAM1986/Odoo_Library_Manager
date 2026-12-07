/** @odoo-module **/
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { Component, onWillStart, useState } from "@odoo/owl";
import {
    LIBRARY_THEMES,
    applyLibraryTheme,
    getStoredLibraryTheme,
} from "@library_manager/js/library_theme_service";


const KANBAN_MODELS = ["library.book", "library.author", "library.member"];


function todayString() {
    const d = new Date();
    const month = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${d.getFullYear()}-${month}-${day}`;
}

export class LibraryDashboard extends Component {
    static template = "library_manager.Dashboard";

    // Inicializa el estado y servicios del componente.
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.themes = LIBRARY_THEMES.map((theme) => ({ ...theme, label: _t(theme.label) }));
        this.themesAriaLabel = _t("Library themes");
        this.refreshLabel = _t("Refresh");
        this.state = useState({
            sections: [],
            theme: getStoredLibraryTheme(),
            heroTitle: _t("Your library, in good company."),
            heroSubtitle: _t("A thoughtful overview of books, readers and loans."),
            heroKicker: _t("A library in motion"),
            heroMessage: _t("Good stories always find their next reader."),
            heroDetail: _t("Your collection, members and everyday activity — at a glance."),
        });
        applyLibraryTheme(this.state.theme);
        onWillStart(() => this.loadStats());
    }

    // Aplica el tema seleccionado.
    setTheme(themeId) {
        this.state.theme = applyLibraryTheme(themeId);
    }


    // Define las secciones y tarjetas del dashboard.
    getSections() {
        const today = todayString();
        return [
            {
                title: _t("Books"),
                icon: "fa-book",
                cards: [
                    { label: _t("Available books"), model: "library.book", domain: [["state", "=", "available"]], state: "available", color: "success", icon: "fa-check-circle" },
                    { label: _t("Borrowed books"), model: "library.book", domain: [["state", "=", "borrowed"]], state: "borrowed", color: "warning", icon: "fa-hand-paper-o" },
                    { label: _t("Lost books"), model: "library.book", domain: [["state", "=", "lost"]], state: "lost", color: "danger", icon: "fa-question-circle" },
                ],
            },
            {
                title: _t("Members"),
                icon: "fa-users",
                cards: [
                    { label: _t("Active members"), model: "library.member", domain: [["state", "=", "active"]], state: "active", color: "success", icon: "fa-user" },
                    { label: _t("Suspended members"), model: "library.member", domain: [["state", "=", "suspended"]], state: "suspended", color: "danger", icon: "fa-ban" },
                ],
            },
            {
                title: _t("Loans"),
                icon: "fa-exchange",
                cards: [
                    { label: _t("Draft loans"), model: "library.loan", domain: [["state", "=", "draft"]], state: "draft", color: "info", icon: "fa-pencil" },
                    { label: _t("Ongoing loans"), model: "library.loan", domain: [["state", "=", "ongoing"]], state: "ongoing", color: "warning", icon: "fa-exchange" },
                    { label: _t("Overdue loans"), model: "library.loan", domain: [["state", "=", "ongoing"], ["due_date", "<", today]], color: "danger", icon: "fa-clock-o" },
                    { label: _t("Returned loans"), model: "library.loan", domain: [["state", "=", "returned"]], state: "returned", color: "success", icon: "fa-undo" },
                    { label: _t("Cancelled loans"), model: "library.loan", domain: [["state", "=", "cancelled"]], state: "cancelled", color: "secondary", icon: "fa-ban" },
                ],
            },
            {
                title: _t("Reservations"),
                icon: "fa-list-ol",
                cards: [
                    { label: _t("Draft reservations"), model: "library.reservation", domain: [["state", "=", "draft"]], state: "draft", color: "info", icon: "fa-pencil" },
                    { label: _t("Pending reservations"), model: "library.reservation", domain: [["state", "=", "pending"]], state: "pending", color: "warning", icon: "fa-clock-o" },
                    { label: _t("Available reservations"), model: "library.reservation", domain: [["state", "=", "available"]], state: "available", color: "primary", icon: "fa-check-circle" },
                    { label: _t("Fulfilled reservations"), model: "library.reservation", domain: [["state", "=", "fulfilled"]], state: "fulfilled", color: "success", icon: "fa-check" },
                    { label: _t("Cancelled reservations"), model: "library.reservation", domain: [["state", "=", "cancelled"]], state: "cancelled", color: "secondary", icon: "fa-ban" },
                ],
            },
            {
                title: _t("Late Fees"),
                icon: "fa-money",
                cards: [
                    { label: _t("Unpaid late fees"), model: "library.late.fee", domain: [["state", "=", "unpaid"]], state: "unpaid", color: "danger", icon: "fa-exclamation-circle" },
                    { label: _t("Paid late fees"), model: "library.late.fee", domain: [["state", "=", "paid"]], state: "paid", color: "success", icon: "fa-check-circle" },
                ],
            },
        ];
    }


    // Cuenta registros agrupados por estado.
    async countByState(model) {
        const groups = await this.orm.readGroup(model, [], ["state"], ["state"]);
        const byState = {};
        for (const group of groups) {
            const count = group.__count ?? group.state_count ?? 0;
            byState[group.state] = (byState[group.state] || 0) + count;
        }
        return byState;
    }

    // Carga los contadores del dashboard.
    async loadStats() {
        const sections = this.getSections();
        const cards = sections.flatMap((section) => section.cards);


        const groupedModels = [
            ...new Set(cards.filter((card) => card.state).map((card) => card.model)),
        ];
        const singleCards = cards.filter((card) => !card.state);

        const [grouped, singleCounts] = await Promise.all([
            Promise.all(groupedModels.map((model) => this.countByState(model))),
            Promise.all(
                singleCards.map((card) => this.orm.searchCount(card.model, card.domain))
            ),
        ]);
        const countsByModel = Object.fromEntries(
            groupedModels.map((model, index) => [model, grouped[index]])
        );
        cards.forEach((card) => {
            if (card.state) {
                card.count = countsByModel[card.model][card.state] || 0;
            }
        });
        singleCards.forEach((card, index) => {
            card.count = singleCounts[index];
        });
        this.state.sections = sections;
    }


    // Abre la lista filtrada de la tarjeta.
    openCard(card) {


        const views = KANBAN_MODELS.includes(card.model)
            ? [[false, "kanban"], [false, "list"], [false, "form"]]
            : [[false, "list"], [false, "form"]];
        this.action.doAction({
            type: "ir.actions.act_window",
            name: card.label,
            res_model: card.model,
            views,
            domain: card.domain,
        });
    }
}

registry.category("actions").add("library_manager.dashboard", LibraryDashboard);