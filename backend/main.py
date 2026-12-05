
from pathlib import Path
from datetime import date
from typing import Optional
import os
import logging

import joblib
import pandas as pd
import mysql.connector

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


# --------------------------------------------------
# LOGGING
# --------------------------------------------------

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# --------------------------------------------------
# 1. CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
FRONTEND_DIR = PROJECT_DIR / "frontend"

load_dotenv(BASE_DIR / ".env")

DB_CONFIG = {
    "host": os.getenv("DB_HOST"),
    "port": int(os.getenv("DB_PORT", "3306")),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "database": os.getenv("DB_NAME")
}


def get_db_connection():
    return mysql.connector.connect(**DB_CONFIG)


# --------------------------------------------------
# 2. LOAD MACHINE LEARNING MODEL
# --------------------------------------------------

MODEL_PATH = PROJECT_DIR / "models" / "retail_demand_model.joblib"

if not MODEL_PATH.exists():
    raise FileNotFoundError(f"Model not found: {MODEL_PATH}")

model_bundle = joblib.load(MODEL_PATH)

model = model_bundle["model"]
model_name = model_bundle["model_name"]
required_features = model_bundle["features"]


# --------------------------------------------------
# 3. FASTAPI APPLICATION
# --------------------------------------------------

if not FRONTEND_DIR.exists():
    raise FileNotFoundError(f"Frontend folder not found: {FRONTEND_DIR}")
app = FastAPI(
    title="Retail Demand Forecasting and Inventory Management API",
    description="ML-powered retail demand forecasting and inventory management",
    version="5.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://retailiq-frontend-ten.vercel.app"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount(
    "/static",
    StaticFiles(directory=str(FRONTEND_DIR)),
    name="static"
)


# --------------------------------------------------
# 4. USER INPUT
# --------------------------------------------------

class PredictionRequest(BaseModel):
    store_id: int = Field(..., ge=1, le=5)
    product_id: int = Field(..., ge=1)
    unit_price: float = Field(..., gt=0)
    promotion: int = Field(..., ge=0, le=1)
    holiday: int = Field(..., ge=0, le=1)
    forecast_date: Optional[date] = None


# --------------------------------------------------
# 5. FETCH HISTORICAL DATA
# --------------------------------------------------

def get_sales_history(store_id, product_id):

    connection = get_db_connection()

    try:
        query = """
            SELECT
                s.sales_date AS Date,
                s.store_id AS StoreID,
                s.product_id AS ProductID,
                p.product_name AS ProductName,
                p.category AS Category,
                st.store_city AS StoreCity,
                s.unit_price AS UnitPrice,
                s.promotion AS Promotion,
                s.holiday AS Holiday,
                s.units_sold AS UnitsSold,
                i.stock_on_hand AS StockOnHand,
                i.on_order_units AS OnOrderUnits,
                i.days_to_delivery AS DaysToDelivery,
                i.stockout_flag AS StockoutFlag
            FROM sales_history s
            JOIN stores st
                ON s.store_id = st.store_id
            JOIN products p
                ON s.product_id = p.product_id
            JOIN inventory_history i
                ON s.sales_date = i.inventory_date
                AND s.store_id = i.store_id
                AND s.product_id = i.product_id
            WHERE s.store_id = %s
              AND s.product_id = %s
            ORDER BY s.sales_date
        """

        history = pd.read_sql(
            query,
            connection,
            params=(store_id, product_id)
        )

        if history.empty:
            raise ValueError(
                "No historical records found for this store and product."
            )

        history["Date"] = pd.to_datetime(history["Date"])

        return history

    finally:
        connection.close()


# --------------------------------------------------
# 6. AUTOMATIC FEATURE ENGINEERING
# --------------------------------------------------

def build_features(
    store_id,
    product_id,
    unit_price,
    promotion,
    holiday,
    forecast_date=None
):

    history = get_sales_history(store_id, product_id)

    if len(history) < 28:
        raise ValueError("At least 28 historical records are required.")

    history = history.sort_values("Date").reset_index(drop=True)

    sales = history["UnitsSold"].astype(float)

    # Default forecast date: next day after historical data.
    # Default forecast date: today's date.
    if forecast_date is None:
        forecast_date = pd.Timestamp(date.today())
    else:
        forecast_date = pd.to_datetime(forecast_date)

    latest_historical_date = pd.to_datetime(history["Date"].max())

    if forecast_date.date() <= latest_historical_date.date():
        raise ValueError(
            "Forecast date must be after the latest historical sales date: "
            f"{latest_historical_date.date()}"
        )

    latest_record = history.iloc[-1]

    features = {
        "UnitPrice": float(unit_price),
        "Promotion": int(promotion),
        "Holiday": int(holiday),
        "Day": forecast_date.day,
        "Month": forecast_date.month,
        "DayOfWeek": forecast_date.dayofweek,
        "DayOfYear": forecast_date.dayofyear,
        "IsWeekend": int(forecast_date.dayofweek >= 5),
        "Sales_Lag_1": sales.iloc[-1],
        "Sales_Lag_7": sales.iloc[-7],
        "Sales_Lag_14": sales.iloc[-14],
        "Rolling_Mean_7": sales.iloc[-7:].mean(),
        "Rolling_Mean_28": sales.iloc[-28:].mean(),
        "Rolling_Std_7": sales.iloc[-7:].std(),
        "StoreID": store_id,
        "ProductID": product_id,
        "StoreCity": latest_record["StoreCity"],
        "Category": latest_record["Category"]
    }

    input_df = pd.DataFrame([features])[required_features]

    return forecast_date, input_df, latest_record


# --------------------------------------------------
# 6A. RECURSIVE 14-DAY FORECAST FEATURES
# --------------------------------------------------

def build_recursive_feature_row(
    sales_values,
    store_id,
    product_id,
    unit_price,
    promotion,
    holiday,
    forecast_date,
    latest_record
):
    if len(sales_values) < 28:
        raise ValueError("At least 28 sales values are required.")

    sales = pd.Series(sales_values, dtype=float)

    features = {
        "UnitPrice": float(unit_price),
        "Promotion": int(promotion),
        "Holiday": int(holiday),

        "Day": forecast_date.day,
        "Month": forecast_date.month,
        "DayOfWeek": forecast_date.dayofweek,
        "DayOfYear": forecast_date.dayofyear,
        "IsWeekend": int(forecast_date.dayofweek >= 5),

        "Sales_Lag_1": sales.iloc[-1],
        "Sales_Lag_7": sales.iloc[-7],
        "Sales_Lag_14": sales.iloc[-14],

        "Rolling_Mean_7": sales.iloc[-7:].mean(),
        "Rolling_Mean_28": sales.iloc[-28:].mean(),
        "Rolling_Std_7": sales.iloc[-7:].std(),

        "StoreID": store_id,
        "ProductID": product_id,
        "StoreCity": latest_record["StoreCity"],
        "Category": latest_record["Category"]
    }

    input_df = pd.DataFrame([features])[required_features]

    return input_df

# --------------------------------------------------
# 7. INVENTORY RECOMMENDATION ENGINE
# --------------------------------------------------

def generate_inventory_recommendation(
    predicted_demand,
    stock_on_hand,
    on_order_units,
    days_to_delivery
):

    predicted_demand = max(0, float(predicted_demand))
    stock_on_hand = max(0, float(stock_on_hand))
    on_order_units = max(0, float(on_order_units))
    days_to_delivery = max(0, int(days_to_delivery))

    # Initial business assumption:
    # Half-day demand is maintained as safety stock.
    safety_stock_days = 0.5

    safety_stock = predicted_demand * safety_stock_days

    lead_time_demand = predicted_demand * days_to_delivery

    inventory_position = stock_on_hand + on_order_units

    target_stock = (
        lead_time_demand
        + predicted_demand
        + safety_stock
    )

    recommended_order = max(
        0,
        round(target_stock - inventory_position)
    )

    if inventory_position < lead_time_demand + safety_stock:
        inventory_status = "Low Stock"

    elif inventory_position < target_stock:
        inventory_status = "Moderate Stock"

    else:
        inventory_status = "Sufficient Stock"

    if stock_on_hand < lead_time_demand:
        stockout_risk = "High"

    elif stock_on_hand < lead_time_demand + safety_stock:
        stockout_risk = "Medium"

    else:
        stockout_risk = "Low"

    return {
        "stock_on_hand": round(stock_on_hand, 2),
        "on_order_units": round(on_order_units, 2),
        "total_inventory_including_orders": round(inventory_position, 2),
        "days_to_delivery": days_to_delivery,

        "estimated_coverage_days": round(
            inventory_position / predicted_demand, 2
        ) if predicted_demand > 0 else None,

        "safety_stock": round(safety_stock, 2),
        "recommended_order_quantity": recommended_order,
        "inventory_status": inventory_status,
        "stockout_risk": stockout_risk
    }


# --------------------------------------------------
# 8. SAVE PREDICTION TO MYSQL
# --------------------------------------------------

def save_prediction(
    store_id,
    product_id,
    forecast_date,
    predicted_demand,
    inventory
):

    connection = get_db_connection()

    try:
        cursor = connection.cursor()

        query = """
            INSERT INTO predictions (
                store_id,
                product_id,
                forecast_date,
                predicted_units,
                recommended_order_quantity,
                inventory_status,
                stockout_risk,
                model_name
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """

        values = (
            store_id,
            product_id,
            forecast_date.date(),
            round(predicted_demand, 2),
            inventory["recommended_order_quantity"],
            inventory["inventory_status"],
            inventory["stockout_risk"],
            model_name
        )

        cursor.execute(query, values)
        connection.commit()

        return cursor.lastrowid

    finally:
        connection.close()


# --------------------------------------------------
# 9. HOME AND HEALTH
# --------------------------------------------------

@app.get("/")
def home():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/health")
def health_check():

    return {
        "status": "Active",
        "message": "Retail Demand Forecasting API is running!",
        "model": model_name,
        "database": "MySQL"
    }


# --------------------------------------------------
# 10. MODEL INFORMATION
# --------------------------------------------------

@app.get("/model-info")
def model_info():

    return {
        "model_name": model_name,
        "target": model_bundle["target"],
        "required_features": required_features,
        "metrics": model_bundle["metrics"]
    }


# --------------------------------------------------
# 11. GET STORES
# --------------------------------------------------

@app.get("/stores")
def get_stores():

    connection = get_db_connection()

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT store_id, store_city
            FROM stores
            ORDER BY store_id
        """)

        return cursor.fetchall()

    except Exception as error:
        logger.exception("Error fetching stores")
        raise HTTPException(status_code=500, detail=str(error))

    finally:
        connection.close()


# --------------------------------------------------
# 12. GET PRODUCTS
# --------------------------------------------------

@app.get("/products")
def get_products():

    connection = get_db_connection()

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT product_id, product_name, category
            FROM products
            ORDER BY product_id
        """)

        return cursor.fetchall()

    except Exception as error:
        logger.exception("Error fetching products")
        raise HTTPException(status_code=500, detail=str(error))

    finally:
        connection.close()


# --------------------------------------------------
# 13. DASHBOARD STATISTICS
# --------------------------------------------------

@app.get("/dashboard-stats")
def dashboard_stats():

    connection = get_db_connection()

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                COUNT(*) AS total_predictions,

                COALESCE(
                    AVG(predicted_units), 0
                ) AS average_demand,

                COALESCE(
                    SUM(
                        CASE
                            WHEN stockout_risk = 'High'
                            THEN 1
                            ELSE 0
                        END
                    ), 0
                ) AS high_risk_count,

                COALESCE(
                    SUM(recommended_order_quantity), 0
                ) AS total_recommended_orders

            FROM predictions
        """)

        result = cursor.fetchone()

        return {
            "total_predictions": int(result["total_predictions"]),
            "average_demand": round(float(result["average_demand"]), 2),
            "high_risk_count": int(result["high_risk_count"]),
            "total_recommended_orders": int(
                result["total_recommended_orders"]
            )
        }

    except Exception as error:
        logger.exception("Error fetching dashboard statistics")
        raise HTTPException(status_code=500, detail=str(error))

    finally:
        connection.close()


# --------------------------------------------------
# 14. PREDICTION HISTORY
# --------------------------------------------------

@app.get("/predictions")
def get_predictions():

    connection = get_db_connection()

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                p.prediction_id,
                p.store_id,
                st.store_city AS store_name,
                p.product_id,
                pr.product_name,
                p.forecast_date,
                p.predicted_units,
                p.recommended_order_quantity,
                p.inventory_status,
                p.stockout_risk,
                p.model_name,
                p.created_at

            FROM predictions p

            JOIN stores st
                ON p.store_id = st.store_id

            JOIN products pr
                ON p.product_id = pr.product_id

            ORDER BY p.created_at DESC
        """)

        records = cursor.fetchall()

        for record in records:

            record["forecast_date"] = str(record["forecast_date"])
            record["created_at"] = str(record["created_at"])

            record["predicted_units"] = float(
                record["predicted_units"]
            )

            record["recommended_order_quantity"] = int(
                record["recommended_order_quantity"]
            )

        return records

    except Exception as error:
        logger.exception("Error fetching prediction history")
        raise HTTPException(status_code=500, detail=str(error))

    finally:
        connection.close()


# --------------------------------------------------
# 15. DEMAND AND INVENTORY PREDICTION
# --------------------------------------------------

@app.post("/predict")
def predict_demand(request: PredictionRequest):

    try:

        forecast_date, input_df, latest_record = build_features(
            request.store_id,
            request.product_id,
            request.unit_price,
            request.promotion,
            request.holiday,
            request.forecast_date
        )

        prediction = model.predict(input_df)[0]

        predicted_demand = max(
            0.0,
            float(prediction)
        )

        inventory = generate_inventory_recommendation(
            predicted_demand,
            latest_record["StockOnHand"],
            latest_record["OnOrderUnits"],
            latest_record["DaysToDelivery"]
        )

        prediction_id = save_prediction(
            request.store_id,
            request.product_id,
            forecast_date,
            predicted_demand,
            inventory
        )

        return {
            "prediction_id": prediction_id,
            "store_id": request.store_id,
            "product_id": request.product_id,
            "forecast_date": str(forecast_date.date()),
            "predicted_units": round(predicted_demand, 2),
            "model_name": model_name,
            "features_generated": len(required_features),
            "inventory_recommendation": inventory,
            "message": "Prediction generated and saved to MySQL successfully"
        }

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except Exception as error:

        logger.exception("Unexpected error during demand prediction")

        raise HTTPException(
            status_code=500,
            detail=str(error)
        )
    
# --------------------------------------------------
# 16. RECURSIVE 14-DAY DEMAND FORECAST
# --------------------------------------------------

@app.post("/predict-14-days")
def predict_next_14_days(request: PredictionRequest):

    try:
        history = get_sales_history(
            request.store_id,
            request.product_id
        )

        history = history.sort_values(
            "Date"
        ).reset_index(drop=True)

        if len(history) < 28:
            raise ValueError(
                "At least 28 historical records are required."
            )

        latest_record = history.iloc[-1]

        latest_historical_date = pd.to_datetime(
            latest_record["Date"]
        )

        if request.forecast_date is None:
            start_date = (
                latest_historical_date + pd.Timedelta(days=1)
            )
        else:
            start_date = pd.Timestamp(
                request.forecast_date
            )

        if start_date.date() <= latest_historical_date.date():
            raise ValueError(
                "Forecast start date must be after "
                f"{latest_historical_date.date()}."
            )

        # Start with actual historical sales.
        sales_values = (
            history["UnitsSold"].astype(float).tolist()
        )

        forecasts = []

        # Generate 14 sequential predictions.
        for day_number in range(1, 15):

            forecast_date = (
                start_date + pd.Timedelta(days=day_number - 1)
            )

            # Generate features using actual history
            # and predictions from previous forecast days.
            input_df = build_recursive_feature_row(
                sales_values,
                request.store_id,
                request.product_id,
                request.unit_price,
                request.promotion,
                request.holiday,
                forecast_date,
                latest_record
            )

            prediction = model.predict(input_df)[0]

            predicted_demand = max(
                0.0,
                float(prediction)
            )

            # Append predicted demand so the next day's
            # lag and rolling features use this prediction.
            sales_values.append(predicted_demand)

            # Inventory recommendation uses the current
            # recorded inventory snapshot.
            inventory = generate_inventory_recommendation(
                predicted_demand,
                latest_record["StockOnHand"],
                latest_record["OnOrderUnits"],
                latest_record["DaysToDelivery"]
            )

            prediction_id = save_prediction(
                request.store_id,
                request.product_id,
                forecast_date,
                predicted_demand,
                inventory
            )

            forecasts.append({
                "day": day_number,
                "prediction_id": prediction_id,
                "forecast_date": str(forecast_date.date()),
                "predicted_units": round(
                    predicted_demand, 2
                ),
                "inventory_recommendation": inventory
            })

        return {
            "status": "success",
            "store_id": request.store_id,
            "product_id": request.product_id,
            "model_name": model_name,
            "forecast_horizon": 14,
            "historical_data_through": str(
                latest_historical_date.date()
            ),
            "forecast_start_date": str(start_date.date()),
            "forecast_end_date": str(
                (start_date + pd.Timedelta(days=13)).date()
            ),
            "forecast_method": "Recursive 14-day forecasting",
            "forecasts": forecasts,
            "message": "14-day forecasts generated and saved."
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except Exception as error:
        logger.exception(
            "14-day forecasting failed"
        )

        raise HTTPException(
            status_code=500,
            detail=str(error)
        )

