// COD Reconciliation — Finance Screen Logic

(function () {
    "use strict";

    const datePicker = document.getElementById("date-picker");
    const btnLoad = document.getElementById("btn-load");
    const statusMsg = document.getElementById("status-msg");
    const summaryBody = document.getElementById("summary-body");

    // Default date to today (YYYY-MM-DD)
    const today = new Date();
    datePicker.value = today.getFullYear() + "-" +
        String(today.getMonth() + 1).padStart(2, "0") + "-" +
        String(today.getDate()).padStart(2, "0");

    // Event listeners
    btnLoad.addEventListener("click", loadSummary);
    datePicker.addEventListener("keydown", function (e) {
        if (e.key === "Enter") loadSummary();
    });

    async function loadSummary() {
        const date = datePicker.value;
        if (!date) {
            showStatus("Please select a date", true);
            return;
        }

        showStatus("Loading...", false);
        btnLoad.disabled = true;

        try {
            const res = await fetch("/cod/summary?date=" + encodeURIComponent(date));
            if (!res.ok) {
                const err = await res.json().catch(function () { return {}; });
                throw new Error(err.detail || "Server error " + res.status);
            }
            const data = await res.json();
            renderTable(data);
            showStatus(data.length + " rider(s) found", false);
        } catch (err) {
            showStatus(err.message, true);
            renderEmpty("Error loading data");
        } finally {
            btnLoad.disabled = false;
        }
    }

    function renderTable(rows) {
        if (!rows || rows.length === 0) {
            renderEmpty("No data for this date");
            return;
        }

        var html = "";
        for (var i = 0; i < rows.length; i++) {
            var r = rows[i];
            var rowClass = r.flagged ? ' class="flagged"' : "";
            html += "<tr" + rowClass + ">";
            html += "<td>" + escapeHtml(r.rider_id) + "</td>";
            html += '<td class="num">' + r.parcels + "</td>";
            html += '<td class="num">' + formatThb(r.expected_thb) + "</td>";
            html += '<td class="num">' + formatThb(r.recorded_thb) + "</td>";
            html += '<td class="num variance">' + formatVariance(r.variance_thb) + "</td>";
            html += "<td>" + flagBadge(r.flagged) + "</td>";
            html += "<td>" + settledBadge(r.settled) + "</td>";
            html += "<td>" + settleButton(r.rider_id, r.settled) + "</td>";
            html += "</tr>";
        }
        summaryBody.innerHTML = html;

        // Attach settle button handlers
        var buttons = summaryBody.querySelectorAll(".btn-settle");
        for (var j = 0; j < buttons.length; j++) {
            buttons[j].addEventListener("click", handleSettle);
        }
    }

    function renderEmpty(message) {
        summaryBody.innerHTML = '<tr class="empty-row"><td colspan="8">' +
            escapeHtml(message) + "</td></tr>";
    }

    async function handleSettle(e) {
        var btn = e.currentTarget;
        var riderId = btn.getAttribute("data-rider");
        var date = datePicker.value;

        btn.disabled = true;
        btn.textContent = "Settling...";

        try {
            var res = await fetch("/cod/settle", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ rider_id: riderId, date: date })
            });

            if (!res.ok) {
                var err = await res.json().catch(function () { return {}; });
                throw new Error(err.detail || "Failed to settle");
            }

            // Update the row visually without full reload
            var row = btn.closest("tr");
            var settledCell = row.children[6];
            settledCell.innerHTML = settledBadge(true);
            btn.textContent = "Settled";
            btn.disabled = true;
        } catch (err) {
            btn.disabled = false;
            btn.textContent = "Settle";
            showStatus("Settle failed: " + err.message, true);
        }
    }

    // Helpers

    function formatThb(value) {
        if (value == null) return "—";
        return Number(value).toLocaleString("th-TH");
    }

    function formatVariance(value) {
        if (value == null) return "—";
        var formatted = Number(value).toLocaleString("th-TH");
        if (value < 0) return formatted;
        if (value > 0) return "+" + formatted;
        return "0";
    }

    function flagBadge(flagged) {
        if (flagged) {
            return '<span class="badge-flagged">FLAGGED</span>';
        }
        return '<span class="badge-ok">OK</span>';
    }

    function settledBadge(settled) {
        if (settled) {
            return '<span class="badge-settled">Settled</span>';
        }
        return '<span class="badge-unsettled">Pending</span>';
    }

    function settleButton(riderId, settled) {
        if (settled) {
            return '<button class="btn-settle" data-rider="' + escapeAttr(riderId) +
                '" disabled>Settled</button>';
        }
        return '<button class="btn-settle" data-rider="' + escapeAttr(riderId) +
            '">Settle</button>';
    }

    function showStatus(msg, isError) {
        statusMsg.textContent = msg;
        statusMsg.className = "status-msg" + (isError ? " error" : "");
    }

    function escapeHtml(str) {
        var div = document.createElement("div");
        div.appendChild(document.createTextNode(str));
        return div.innerHTML;
    }

    function escapeAttr(str) {
        return str.replace(/&/g, "&amp;").replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }
})();
