/** @odoo-module **/

import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { serializeDate } from "@web/core/l10n/dates";
import { calendarView } from "@web/views/calendar/calendar_view";
import { CalendarController } from "@web/views/calendar/calendar_controller";
import { CalendarRenderer } from "@web/views/calendar/calendar_renderer";
import { CalendarCommonRenderer } from "@web/views/calendar/calendar_common/calendar_common_renderer";
import { CalendarYearRenderer } from "@web/views/calendar/calendar_year/calendar_year_renderer";
import { Component, onWillStart } from "@odoo/owl";

// Cada día se pinta con un único color. Si en la misma fecha hay eventos de
// categorías distintas se usa el color "multiple", sin aplicar prioridades.
const KIND_COLOR = {
    start: "#5794dd",
    pending: "#dc8534",
    overdue: "#ee2d2d",
    completed: "#61c36e",
    return: "#61c36e",
    muted: "#adb5bd",
    multiple: "#8e5bd0",
};

const KIND_CLASS = {
    start: "o_library_day_start",
    pending: "o_library_day_pending",
    overdue: "o_library_day_overdue",
    completed: "o_library_day_return",
    return: "o_library_day_return",
    muted: "o_library_day_muted",
    multiple: "o_library_day_multiple",
};

const MINI_CLASS_BY_KIND = {
    start: "o_library_cal_day_start",
    pending: "o_library_cal_day_pending",
    overdue: "o_library_cal_day_overdue",
    completed: "o_library_cal_day_return",
    return: "o_library_cal_day_return",
    muted: "o_library_cal_day_muted",
    multiple: "o_library_cal_day_multiple",
};

function eventKind(event) {
    if (event.loan_state === "cancelled" || event.loan_state === "lost") {
        return "muted";
    }
    if (event.event_type === "loan") {
        return "start";
    }
    if (event.event_type === "due") {
        return event.is_overdue ? "overdue" : "pending";
    }
    if (event.event_type === "return") {
        return "return";
    }
    return "muted";
}

function recordKind(record) {
    const raw = record.rawRecord || {};
    return eventKind({
        loan_state: raw.loan_state,
        event_type: raw.event_type,
        is_overdue: raw.is_overdue,
        return_date: raw.return_date,
    });
}

function dayKind(kinds) {
    if (!kinds || !kinds.size) {
        return "";
    }
    return kinds.size > 1 ? "multiple" : kinds.values().next().value;
}

function statusLabel(value) {
    // searchRead devuelve solo la clave de la selección, no la etiqueta
    // traducida, así que hay que traducirla aquí. El vencimiento de un préstamo
    // devuelto a tiempo ya no existe como evento: sólo se ve la devolución.
    const key = Array.isArray(value) ? value[0] : value;
    switch (key) {
        case "start":
            return _t("Loan start");
        case "expected":
            return _t("Expected end");
        case "overdue":
            return _t("Overdue");
        case "returned":
            return _t("Return date");
        case "muted":
            return _t("Cancelled / lost");
        default:
            return "";
    }
}

class LibraryLoanEventDayDialog extends Component {
    static template = "library_manager.LoanEventCalendar.DayEventsDialog";
    static props = {
        events: Array,
        openLoan: Function,
        close: { type: Function, optional: true },
    };

    get openLoanLabel() {
        return _t("Open Loan");
    }

    get emptyLabel() {
        return _t("No events on this date.");
    }

    openLoan(loanId) {
        if (this.props.close) {
            this.props.close();
        }
        this.props.openLoan(loanId);
    }
}

/**
 * Calendario de préstamos sin barras ni chips: cada fecha se pinta como fondo
 * de la casilla del día. El controlador agrupa las categorías presentes en cada
 * fecha y abre un diálogo con los eventos al pinchar una casilla.
 */
export class LibraryLoanEventCalendarController extends CalendarController {
    setup() {
        super.setup();
        this.eventKindsByDate = new Map();
        onWillStart(() => this.loadEventDays());
    }

    async loadEventDays() {
        const events = await this.orm.searchRead(
            "library.loan.event",
            [],
            ["event_date", "event_type", "loan_state", "is_overdue", "return_date"],
            { limit: 10000 }
        );
        this.eventKindsByDate = new Map();
        for (const event of events) {
            if (!event.event_date) {
                continue;
            }
            const kinds = this.eventKindsByDate.get(event.event_date) || new Set();
            kinds.add(eventKind(event));
            this.eventKindsByDate.set(event.event_date, kinds);
        }
    }

    get datePickerProps() {
        return {
            ...super.datePickerProps,
            dayCellClass: (date) => {
                const kind = dayKind(this.eventKindsByDate.get(serializeDate(date)));
                return MINI_CLASS_BY_KIND[kind] || "";
            },
            onSelect: (date) => this.showDayEvents(serializeDate(date)),
        };
    }

    get rendererProps() {
        return {
            ...super.rendererProps,
            dayKinds: this.eventKindsByDate,
            showDayEvents: (date) => this.showDayEvents(date),
        };
    }

    async showDayEvents(date) {
        const events = await this.orm.searchRead(
            "library.loan.event",
            [["event_date", "=", date]],
            [
                "id",
                "event_label",
                "event_type",
                "event_status",
                "loan_id",
                "loan_state",
                "is_overdue",
                "return_date",
            ],
            { limit: 100 }
        );
        const dialogEvents = events
            .map((event) => ({
                ...event,
                label: event.event_label || "",
                typeLabel: statusLabel(event.event_status),
            }))
            .sort((a, b) => a.event_type.localeCompare(b.event_type));
        this.displayDialog(
            LibraryLoanEventDayDialog,
            {
                events: dialogEvents,
                openLoan: (loanId) => this.openLoan(loanId),
            },
            { title: _t("Loan Events"), size: "md" }
        );
    }

    openLoan(loanId) {
        // Los Many2one del ORM llegan como [id, display_name]; res_id debe ser
        // solo el id numérico (antes se pasaba "1,LN0001" y fallaba el webRead).
        let id = Array.isArray(loanId) ? loanId[0] : loanId;
        if (typeof id === "string" && id.includes(",")) {
            id = id.split(",")[0];
        }
        id = Number(id);
        if (!id) {
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "library.loan",
            res_id: id,
            views: [[false, "form"]],
            view_mode: "form",
            target: "current",
        });
    }
}

// Compartido con la vista anual, que en Odoo ya usa eventos de fondo.
const backgroundDayMethods = {
    mapRecordsToEvents() {
        const renderedDates = new Set();
        const events = [];
        for (const record of Object.values(this.props.model.records)) {
            const date = serializeDate(record.start);
            if (renderedDates.has(date)) {
                continue;
            }
            renderedDates.add(date);
            const event = this.convertRecordToEvent(record);
            if (event) {
                events.push(event);
            }
        }
        return events;
    },

    convertRecordToEvent(record) {
        const date = serializeDate(record.start);
        const kind = dayKind(this.props.dayKinds && this.props.dayKinds.get(date));
        if (!kind || !recordKind(record)) {
            return null;
        }
        const color = KIND_COLOR[kind];
        return {
            id: record.id,
            title: record.title,
            start: record.start.toFormat("yyyy-MM-dd"),
            end: record.start.plus({ days: 1 }).toFormat("yyyy-MM-dd"),
            allDay: true,
            rendering: "background",
            backgroundColor: color,
            classNames: ["o_library_day_cell", KIND_CLASS[kind]],
        };
    },

    onEventRender(info) {
        const { el, event } = info;
        el.dataset.eventId = event.id;
        const record = this.props.model.records[event.id];
        if (record) {
            const kind = dayKind(this.props.dayKinds && this.props.dayKinds.get(serializeDate(record.start)));
            if (kind) {
                el.classList.add(KIND_CLASS[kind]);
            }
        }
        // No se toca .fc-content: los eventos de fondo no tienen chips.
    },

    onDateClick(info) {
        if (info.jsEvent && info.jsEvent.defaultPrevented) {
            return;
        }
        this.props.showDayEvents(serializeDate(luxon.DateTime.fromJSDate(info.date)));
    },

    onEventClick(info) {
        if (
            (info.jsEvent && info.jsEvent.defaultPrevented) ||
            !info.event ||
            !info.event.start
        ) {
            return;
        }
        this.props.showDayEvents(serializeDate(luxon.DateTime.fromJSDate(info.event.start)));
    },
};

export class LibraryLoanEventCommonRenderer extends CalendarCommonRenderer {}
Object.assign(LibraryLoanEventCommonRenderer.prototype, backgroundDayMethods);

export class LibraryLoanEventYearRenderer extends CalendarYearRenderer {}
Object.assign(LibraryLoanEventYearRenderer.prototype, backgroundDayMethods);

export class LibraryLoanEventRenderer extends CalendarRenderer {
    get legendItems() {
        return [
            { label: _t("Loan start"), className: "o_library_day_start" },
            { label: _t("Expected end"), className: "o_library_day_due" },
            { label: _t("Overdue"), className: "o_library_day_overdue" },
            { label: _t("Return date"), className: "o_library_day_return" },
            { label: _t("Multiple events"), className: "o_library_day_multiple" },
            { label: _t("Cancelled / lost"), className: "o_library_day_muted" },
        ];
    }
}
LibraryLoanEventRenderer.template = "library_manager.LoanEventCalendar.Renderer";

LibraryLoanEventRenderer.components = {
    ...CalendarRenderer.components,
    day: LibraryLoanEventCommonRenderer,
    week: LibraryLoanEventCommonRenderer,
    month: LibraryLoanEventCommonRenderer,
    year: LibraryLoanEventYearRenderer,
};

registry.category("views").add("library_loan_event_calendar", {
    ...calendarView,
    Controller: LibraryLoanEventCalendarController,
    Renderer: LibraryLoanEventRenderer,
});
