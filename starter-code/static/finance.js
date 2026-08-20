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
            var rowClass = r.flagged ? "flagged" : "";
            html += '<tr class="summary-row ' + rowClass + '" data-rider="' + escapeAttr(r.rider_id) + '">';
            html += '<td class="rider-cell"><span class="expand-icon">&#9654;</span> ' + escapeHtml(r.rider_id) + "</td>";
            html += '<td class="num">' + r.parcels + "</td>";
            html += '<td class="num">' + formatThb(r.expected_thb) + "</td>";
            html += '<td class="num">' + formatThb(r.recorded_thb) + "</td>";
            html += '<td class="num variance">' + formatVariance(r.variance_thb) + "</td>";
            html += "<td>" + flagBadge(r.flagged) + "</td>";
            html += "<td>" + settledBadge(r.settled) + "</td>";
            html += "<td>" + settleButton(r.rider_id, r.settled) + "</td>";
            html += "</tr>";
            // Placeholder for detail row (hidden by default)
            html += '<tr class="detail-row hidden" data-detail-for="' + escapeAttr(r.rider_id) + '">';
            html += '<td colspan="8" class="detail-cell"><div class="detail-content">Loading...</div></td>';
            html += "</tr>";
        }
        summaryBody.innerHTML = html;

        // Attach settle button handlers
        var buttons = summaryBody.querySelectorAll(".btn-settle");
        for (var j = 0; j < buttons.length; j++) {
            buttons[j].addEventListener("click", handleSettle);
        }

        // Attach row click handlers for expand
        var summaryRows = summaryBody.querySelectorAll(".summary-row");
        for (var k = 0; k < summaryRows.length; k++) {
            summaryRows[k].addEventListener("click", handleRowClick);
        }
    }

    function renderEmpty(message) {
        summaryBody.innerHTML = '<tr class="empty-row"><td colspan="8">' +
            escapeHtml(message) + "</td></tr>";
    }

    // ─── Expand Row Detail ───────────────────────────────────────

    async function handleRowClick(e) {
        // Don't expand if clicking on a button
        if (e.target.closest(".btn-settle")) return;

        var row = e.currentTarget;
        var riderId = row.getAttribute("data-rider");
        var detailRow = summaryBody.querySelector('[data-detail-for="' + riderId + '"]');

        if (!detailRow) return;

        // Toggle visibility
        if (detailRow.classList.contains("hidden")) {
            detailRow.classList.remove("hidden");
            row.classList.add("expanded");
            row.querySelector(".expand-icon").innerHTML = "&#9660;";
            // Load detail if not already loaded
            if (detailRow.querySelector(".detail-content").textContent === "Loading...") {
                await loadRiderDetail(riderId, detailRow);
            }
        } else {
            detailRow.classList.add("hidden");
            row.classList.remove("expanded");
            row.querySelector(".expand-icon").innerHTML = "&#9654;";
        }
    }

    async function loadRiderDetail(riderId, detailRow) {
        var date = datePicker.value;
        var contentDiv = detailRow.querySelector(".detail-content");

        try {
            var res = await fetch("/cod/summary/" + encodeURIComponent(riderId) + "?date=" + encodeURIComponent(date));
            if (!res.ok) {
                var err = await res.json().catch(function () { return {}; });
                throw new Error(err.detail || "Error " + res.status);
            }
            var parcels = await res.json();
            contentDiv.innerHTML = renderDetailTable(parcels);
        } catch (err) {
            contentDiv.innerHTML = '<p class="detail-error">Failed to load: ' + escapeHtml(err.message) + '</p>';
        }
    }

    function renderDetailTable(parcels) {
        if (!parcels || parcels.length === 0) {
            return '<p class="detail-empty">No parcels found</p>';
        }

        var html = '<table class="detail-table">';
        html += "<thead><tr>";
        html += "<th>Parcel ID</th>";
        html += "<th>Merchant</th>";
        html += "<th>Recipient</th>";
        html += "<th>District</th>";
        html += '<th class="num">COD (THB)</th>';
        html += '<th class="num">Recorded (THB)</th>';
        html += '<th class="num">Variance</th>';
        html += "<th>Status</th>";
        html += "<th>Delivered At</th>";
        html += "<th>Delivery Status</th>";
        html += "</tr></thead><tbody>";

        for (var i = 0; i < parcels.length; i++) {
            var p = parcels[i];
            var pClass = !p.collected ? "missing-collection" : (p.variance_thb !== 0 ? "has-variance" : "");
            html += '<tr class="' + pClass + '">';
            html += "<td><code>" + escapeHtml(p.parcel_id) + "</code></td>";
            html += "<td>" + escapeHtml(p.merchant_id) + "</td>";
            html += "<td>" + escapeHtml(p.recipient_name || "—") + "</td>";
            html += "<td>" + escapeHtml(p.district || "—") + "</td>";
            html += '<td class="num">' + formatThb(p.cod_amount_thb) + "</td>";
            html += '<td class="num">' + formatThb(p.recorded_thb) + "</td>";
            html += '<td class="num variance">' + formatVariance(p.variance_thb) + "</td>";
            html += "<td>" + collectedBadge(p.collected, p.variance_thb) + "</td>";
            html += "<td>" + formatDateTime(p.delivered_at) + "</td>";
            html += "<td>" + renderStatusTimeline(p.history) + "</td>";
            html += "</tr>";
        }

        html += "</tbody></table>";
        return html;
    }

    function renderStatusTimeline(history) {
        if (!history || history.length === 0) return "—";

        var html = '<div class="status-timeline">';
        for (var i = 0; i < history.length; i++) {
            var h = history[i];
            var isLast = (i === history.length - 1);
            var statusClass = "status-step";
            if (isLast) statusClass += " status-current";
            if (h.status === "DELIVERED") statusClass += " status-delivered";
            else if (h.status === "FAILED_DELIVERY") statusClass += " status-failed";

            html += '<span class="' + statusClass + '" title="' + formatDateTime(h.at) + '">';
            html += statusIcon(h.status) + " " + shortStatus(h.status);
            html += '</span>';
            if (!isLast) html += '<span class="status-arrow">→</span>';
        }
        html += '</div>';
        return html;
    }

    function statusIcon(status) {
        switch (status) {
            case "CREATED": return "📦";
            case "PICKED_UP": return "🏍️";
            case "OUT_FOR_DELIVERY": return "🚚";
            case "DELIVERED": return "✅";
            case "FAILED_DELIVERY": return "❌";
            case "RETURNED": return "↩️";
            case "CANCELLED": return "🚫";
            default: return "•";
        }
    }

    function shortStatus(status) {
        switch (status) {
            case "CREATED": return "Created";
            case "PICKED_UP": return "Picked";
            case "OUT_FOR_DELIVERY": return "OFD";
            case "DELIVERED": return "Delivered";
            case "FAILED_DELIVERY": return "Failed";
            case "RETURNED": return "Returned";
            case "CANCELLED": return "Cancelled";
            default: return status;
        }
    }

    function formatDateTime(isoStr) {
        if (!isoStr) return "—";
        // Convert UTC 'Z' string to BKK display
        var d = new Date(isoStr.replace("Z", "+00:00"));
        var bkk = new Date(d.getTime() + 7 * 60 * 60 * 1000);
        var hh = String(bkk.getUTCHours()).padStart(2, "0");
        var mm = String(bkk.getUTCMinutes()).padStart(2, "0");
        return hh + ":" + mm + " BKK";
    }

    // ─── Settle Handler ──────────────────────────────────────────

    async function handleSettle(e) {
        e.stopPropagation(); // prevent row expand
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

    // ─── Helpers ─────────────────────────────────────────────────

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

    function collectedBadge(collected, variance) {
        if (!collected) {
            return '<span class="badge-flagged">NOT RECORDED</span>';
        }
        if (variance !== 0) {
            return '<span class="badge-warning">SHORT</span>';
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
        if (str == null) return "";
        var div = document.createElement("div");
        div.appendChild(document.createTextNode(String(str)));
        return div.innerHTML;
    }

    function escapeAttr(str) {
        return String(str).replace(/&/g, "&amp;").replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }
})();
