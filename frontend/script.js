
const API_URL = "https://retailiq-production-9486c141.up.railway.app";

let predictionHistory = [];
let demandChart = null;
let fourteenDayChart = null;

// -------------------------------
// COMMON API REQUEST FUNCTION
// -------------------------------

async function apiRequest(endpoint, options = {}) {
    const response = await fetch(`${API_URL}${endpoint}`, {
        ...options,
        headers: {
            "Content-Type": "application/json",
            ...(options.headers || {})
        }
    });

    if (!response.ok) {
        const errorText = await response.text();
        throw new Error(`API Error ${response.status}: ${errorText}`);
    }

    return response.json();
}

// -------------------------------
// COMMON HELPER
// -------------------------------

function setText(id, value) {
    const element = document.getElementById(id);

    if (element) {
        element.textContent = value;
    }
}

// -------------------------------
// API CONNECTION STATUS
// -------------------------------

async function checkBackendConnection() {
    const statusElement = document.getElementById("apiStatus");

    if (!statusElement) return;

    statusElement.textContent = "Checking API...";

    try {
        const data = await apiRequest("/health");

        if (data.status === "Active") {
            statusElement.innerHTML =
                '<span class="status-dot online"></span> API Connected';
        } else {
            throw new Error("Backend is not active.");
        }

    } catch (error) {
        statusElement.innerHTML =
            '<span class="status-dot offline"></span> API Offline';

        console.error("API connection failed:", error);
    }
}

// -------------------------------
// LOAD STORES INTO BOTH FORMS
// -------------------------------

// LOAD STORES INTO BOTH FORECAST FORMS
async function loadStores() {
    try {
        const stores = await apiRequest("/stores");

        const dropdownIds = [
            "storeSelect",
            "fourteenStoreSelect"
        ];

        dropdownIds.forEach(id => {
            const select = document.getElementById(id);
            if (!select) return;

            select.innerHTML = '<option value="">Select Store</option>';

            stores.forEach(store => {
                const option = document.createElement("option");
                option.value = store.store_id;
                option.textContent =
                    store.store_city || `Store ${store.store_id}`;

                select.appendChild(option);
            });
        });

    } catch (error) {
        console.error("Unable to load stores:", error);
    }
}


// LOAD PRODUCTS INTO BOTH FORECAST FORMS
async function loadProducts() {
    try {
        const products = await apiRequest("/products");

        const dropdownIds = [
            "productSelect",
            "fourteenProductSelect"
        ];

        dropdownIds.forEach(id => {
            const select = document.getElementById(id);
            if (!select) return;

            select.innerHTML = '<option value="">Select Product</option>';

            products.forEach(product => {
                const option = document.createElement("option");
                option.value = product.product_id;
                option.textContent =
                    product.product_name || `Product ${product.product_id}`;

                select.appendChild(option);
            });
        });

    } catch (error) {
        console.error("Unable to load products:", error);
    }
}
// -------------------------------
// DASHBOARD STATISTICS
// -------------------------------

async function loadDashboardStats() {
    try {
        const stats = await apiRequest("/dashboard-stats");

        setText("totalPredictions", stats.total_predictions ?? 0);

        setText(
            "averageDemand",
            Number(stats.average_demand ?? 0).toFixed(2)
        );

        setText("highRiskCount", stats.high_risk_count ?? 0);

        setText(
            "totalRecommendedOrders",
            stats.total_recommended_orders ?? 0
        );

    } catch (error) {
        console.error("Unable to load dashboard statistics:", error);
    }
}

// -------------------------------
// SINGLE-DAY PREDICTION
// -------------------------------

async function generatePrediction(event) {
    event.preventDefault();

    const storeId = document.getElementById("storeSelect")?.value;
    const productId = document.getElementById("productSelect")?.value;

    const unitPrice = Number(
        document.getElementById("unitPrice")?.value
    );

    if (!storeId || !productId || !unitPrice || unitPrice <= 0) {
        alert("Please enter valid store, product and unit price details.");
        return;
    }

    const button = document.getElementById("predictButton");

    try {
        if (button) {
            button.disabled = true;
            button.textContent = "Generating...";
        }

        const payload = {
            store_id: Number(storeId),
            product_id: Number(productId),
            unit_price: unitPrice,
            promotion: Number(
                document.getElementById("promotion")?.value || 0
            ),
            holiday: Number(
                document.getElementById("holiday")?.value || 0
            )
        };

        const selectedDate =
            document.getElementById("forecastDateInput")?.value;

        if (selectedDate) {
            payload.forecast_date = selectedDate;
        }

        const result = await apiRequest("/predict", {
            method: "POST",
            body: JSON.stringify(payload)
        });

        displayPrediction(result);

        await Promise.all([
            loadDashboardStats(),
            loadPredictionHistory()
        ]);

        alert(
            `Prediction #${result.prediction_id} generated successfully!`
        );

    } catch (error) {
        console.error("Prediction failed:", error);
        alert("Prediction failed: " + error.message);

    } finally {
        if (button) {
            button.disabled = false;
            button.textContent = "Generate Forecast";
        }
    }
}

// -------------------------------
// DISPLAY SINGLE-DAY PREDICTION
// -------------------------------

function displayPrediction(result) {
    const inventory = result.inventory_recommendation || {};

    setText(
        "predictedDemand",
        Number(result.predicted_units ?? 0).toFixed(2)
    );

    setText("forecastDate", result.forecast_date || "N/A");

    setText("stockOnHand", inventory.stock_on_hand ?? "N/A");

    setText("onOrderUnits", inventory.on_order_units ?? "N/A");

    setText(
        "recommendedOrder",
        inventory.recommended_order_quantity ?? "N/A"
    );

    setText("deliveryDays", inventory.days_to_delivery ?? "N/A");

    setText("inventoryStatus", inventory.inventory_status ?? "N/A");

    setText("stockoutRisk", inventory.stockout_risk ?? "N/A");

    document.getElementById("predictionResult")
        ?.classList.remove("hidden");
}

// -------------------------------
// GENERATE 14-DAY FORECAST
// -------------------------------

async function generateFourteenDayForecast(event) {
    event.preventDefault();

    const storeId =
        document.getElementById("fourteenStoreSelect")?.value;

    const productId =
        document.getElementById("fourteenProductSelect")?.value;

    const unitPrice = Number(
        document.getElementById("fourteenUnitPrice")?.value
    );

    const forecastDate =
        document.getElementById("fourteenStartDate")?.value;

    if (!storeId || !productId || !unitPrice || unitPrice <= 0 || !forecastDate) {
        alert("Please complete all 14-day forecast fields.");
        return;
    }

    const button = document.getElementById("fourteenPredictButton");

    try {
        if (button) {
            button.disabled = true;
            button.textContent = "Generating 14-Day Forecast...";
        }

        const payload = {
            store_id: Number(storeId),
            product_id: Number(productId),
            unit_price: unitPrice,
            promotion: Number(
                document.getElementById("fourteenPromotion")?.value || 0
            ),
            holiday: Number(
                document.getElementById("fourteenHoliday")?.value || 0
            ),
            forecast_date: forecastDate
        };

        const result = await apiRequest("/predict-14-days", {
            method: "POST",
            body: JSON.stringify(payload)
        });

        if (!result.forecasts || !Array.isArray(result.forecasts)) {
            throw new Error("The API did not return a valid forecasts list.");
        }

        displayFourteenDayForecast(result);

        await Promise.all([
            loadDashboardStats(),
            loadPredictionHistory()
        ]);

        alert(
            `14-day forecast generated successfully!\n` +
            `${result.forecasts.length} daily predictions saved.`
        );

    } catch (error) {
        console.error("14-day forecast failed:", error);
        alert("14-day forecast failed: " + error.message);

    } finally {
        if (button) {
            button.disabled = false;
            button.textContent = "Generate 14-Day Forecast";
        }
    }
}

// -------------------------------
// DISPLAY 14-DAY FORECAST
// -------------------------------

function displayFourteenDayForecast(result) {
    const forecasts = result.forecasts;

    const demands = forecasts.map(item =>
        Number(item.predicted_units ?? 0)
    );

    const totalDemand = demands.reduce(
        (sum, value) => sum + value,
        0
    );

    const averageDemand = totalDemand / demands.length;

    const highestDemand = Math.max(...demands);
    const lowestDemand = Math.min(...demands);

    setText(
        "fourteenTotalDemand",
        totalDemand.toFixed(2)
    );

    setText(
        "fourteenAverageDemand",
        averageDemand.toFixed(2)
    );

    setText(
        "fourteenHighestDemand",
        highestDemand.toFixed(2)
    );

    setText(
        "fourteenLowestDemand",
        lowestDemand.toFixed(2)
    );

    renderFourteenDayTable(forecasts);
    updateFourteenDayChart(forecasts);

    setText(
        "fourteenDaySummary",
        `The model forecasts a total demand of ${totalDemand.toFixed(2)} units ` +
        `over 14 days, with an average daily demand of ` +
        `${averageDemand.toFixed(2)} units. The highest predicted daily ` +
        `demand is ${highestDemand.toFixed(2)} units, while the lowest is ` +
        `${lowestDemand.toFixed(2)} units.`
    );

    document.getElementById("fourteenDayResults")
        ?.classList.remove("hidden");

    document.getElementById("fourteenDayResults")
        ?.scrollIntoView({
            behavior: "smooth",
            block: "start"
        });
}

// -------------------------------
// RENDER 14-DAY FORECAST TABLE
// -------------------------------

function renderFourteenDayTable(forecasts) {
    const tableBody =
        document.getElementById("fourteenDayTableBody");

    if (!tableBody) return;

    tableBody.innerHTML = "";

    forecasts.forEach((item, index) => {
        const inventory = item.inventory_recommendation || {};

        const row = document.createElement("tr");

        const values = [
            `Day ${index + 1}`,
            item.forecast_date || "N/A",
            Number(item.predicted_units ?? 0).toFixed(2),
            inventory.stock_on_hand ?? "N/A",
            inventory.recommended_order_quantity ?? "N/A",
            inventory.inventory_status ?? "N/A",
            inventory.stockout_risk ?? "N/A",
            item.prediction_id ?? "N/A"
        ];

        values.forEach(value => {
            const cell = document.createElement("td");
            cell.textContent = value;
            row.appendChild(cell);
        });

        tableBody.appendChild(row);
    });
}

// -------------------------------
// 14-DAY FORECAST CHART
// -------------------------------

function updateFourteenDayChart(forecasts) {
    const canvas =
        document.getElementById("fourteenDayChart");

    if (!canvas || typeof Chart === "undefined") return;

    const labels = forecasts.map(item =>
        item.forecast_date
    );

    const values = forecasts.map(item =>
        Number(item.predicted_units ?? 0)
    );

    if (fourteenDayChart) {
        fourteenDayChart.destroy();
    }

    fourteenDayChart = new Chart(canvas, {
        type: "line",

        data: {
            labels,

            datasets: [{
                label: "Predicted Daily Demand",
                data: values,
                borderWidth: 3,
                tension: 0.3,
                fill: false
            }]
        },

        options: {
            responsive: true,
            maintainAspectRatio: false,

            plugins: {
                legend: {
                    display: true
                }
            },

            scales: {
                y: {
                    beginAtZero: true,
                    title: {
                        display: true,
                        text: "Predicted Units"
                    }
                },

                x: {
                    title: {
                        display: true,
                        text: "Forecast Date"
                    }
                }
            }
        }
    });
}

// -------------------------------
// LOAD PREDICTION HISTORY
// -------------------------------

async function loadPredictionHistory() {
    try {
        const data = await apiRequest("/predictions");

        predictionHistory = Array.isArray(data)
            ? data
            : (data.predictions || []);

        renderPredictionHistory(predictionHistory);

        updateDemandChart(predictionHistory);

    } catch (error) {
        console.error("Unable to load prediction history:", error);
    }
}

// -------------------------------
// RENDER HISTORY TABLE
// -------------------------------

function renderPredictionHistory(records) {
    const tableBody =
        document.getElementById("historyTableBody");

    if (!tableBody) return;

    tableBody.innerHTML = "";

    if (!records.length) {
        tableBody.innerHTML =
            '<tr><td colspan="8">No prediction records found.</td></tr>';
        return;
    }

    records.forEach(record => {
        const row = document.createElement("tr");

        const values = [
            record.prediction_id,
            record.store_name || record.store_id,
            record.product_name || record.product_id,
            record.forecast_date,
            Number(record.predicted_units ?? 0).toFixed(2),
            record.recommended_order_quantity ?? 0,
            record.inventory_status || "N/A",
            record.stockout_risk || "N/A"
        ];

        values.forEach(value => {
            const cell = document.createElement("td");
            cell.textContent = value ?? "N/A";
            row.appendChild(cell);
        });

        tableBody.appendChild(row);
    });
}

// -------------------------------
// SEARCH AND FILTER HISTORY
// -------------------------------

function filterHistory() {
    const search = (
        document.getElementById("historySearch")?.value || ""
    ).toLowerCase();

    const riskFilter =
        document.getElementById("riskFilter")?.value || "";

    const filtered = predictionHistory.filter(record => {
        const matchesSearch =
            String(record.prediction_id ?? "").includes(search) ||
            String(record.store_name ?? record.store_id ?? "")
                .toLowerCase().includes(search) ||
            String(record.product_name ?? record.product_id ?? "")
                .toLowerCase().includes(search);

        const matchesRisk =
            !riskFilter ||
            String(record.stockout_risk ?? "").toLowerCase() ===
                riskFilter.toLowerCase();

        return matchesSearch && matchesRisk;
    });

    renderPredictionHistory(filtered);
}

// -------------------------------
// EXPORT HISTORY TO CSV
// -------------------------------

function exportHistoryCSV() {
    if (!predictionHistory.length) {
        alert("No prediction history available to export.");
        return;
    }

    const headers = [
        "Prediction ID",
        "Store",
        "Product",
        "Forecast Date",
        "Predicted Units",
        "Recommended Order",
        "Inventory Status",
        "Stockout Risk"
    ];

    const rows = predictionHistory.map(record => [
        record.prediction_id,
        record.store_name || record.store_id,
        record.product_name || record.product_id,
        record.forecast_date,
        record.predicted_units,
        record.recommended_order_quantity,
        record.inventory_status,
        record.stockout_risk
    ]);

    const csv = [headers, ...rows]
        .map(row =>
            row.map(value =>
                `"${String(value ?? "").replace(/"/g, '""')}"`
            ).join(",")
        )
        .join("\n");

    const blob = new Blob([csv], {
        type: "text/csv;charset=utf-8;"
    });

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = "retail_prediction_history.csv";
    link.click();

    URL.revokeObjectURL(url);
}

// -------------------------------
// DEMAND CHART
// -------------------------------

function updateDemandChart(records) {
    const canvas = document.getElementById("demandChart");

    if (!canvas || typeof Chart === "undefined") return;

    const chartRecords = [...records].reverse();

    const labels = chartRecords.map(record =>
        record.forecast_date || `#${record.prediction_id}`
    );

    const values = chartRecords.map(record =>
        Number(record.predicted_units || 0)
    );

    if (demandChart) {
        demandChart.destroy();
    }

    demandChart = new Chart(canvas, {
        type: "line",

        data: {
            labels,

            datasets: [{
                label: "Predicted Demand",
                data: values,
                borderWidth: 2,
                tension: 0.3,
                fill: false
            }]
        },

        options: {
            responsive: true,
            maintainAspectRatio: false,

            scales: {
                y: {
                    beginAtZero: true
                }
            }
        }
    });
}

// -------------------------------
// LOAD MODEL INFORMATION
// -------------------------------

async function loadModelInfo() {
    try {
        const data = await apiRequest("/model-info");

        setText("modelName", data.model_name || "N/A");

        const metrics = data.metrics || data;

        setText("modelMAE", metrics.MAE ?? metrics.mae ?? "N/A");

        setText("modelRMSE", metrics.RMSE ?? metrics.rmse ?? "N/A");

        const r2 =
            metrics.R2_Score ??
            metrics.r2_score ??
            metrics.r2;

        setText(
            "modelR2",
            r2 !== undefined && r2 !== null
                ? (Number(r2) * 100).toFixed(2) + "%"
                : "N/A"
        );

    } catch (error) {
        console.error("Unable to load model information:", error);
    }
}

// -------------------------------
// REFRESH DASHBOARD
// -------------------------------

async function refreshDashboard() {
    await checkBackendConnection();

    await Promise.all([
        loadStores(),
        loadProducts(),
        loadDashboardStats(),
        loadPredictionHistory(),
        loadModelInfo()
    ]);
}

// -------------------------------
// EVENT LISTENERS
// -------------------------------

document.addEventListener("DOMContentLoaded", () => {
    console.log("RetailIQ JavaScript loaded successfully.");

    document.getElementById("predictionForm")
        ?.addEventListener("submit", generatePrediction);

    document.getElementById("fourteenDayForm")
        ?.addEventListener("submit", generateFourteenDayForecast);

    document.getElementById("historySearch")
        ?.addEventListener("input", filterHistory);

    document.getElementById("riskFilter")
        ?.addEventListener("change", filterHistory);

    document.getElementById("exportCSV")
        ?.addEventListener("click", exportHistoryCSV);

    document.getElementById("refreshButton")
        ?.addEventListener("click", refreshDashboard);

    refreshDashboard();
});
