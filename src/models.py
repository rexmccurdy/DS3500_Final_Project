from pydantic import BaseModel, Field



class HealthResponse(BaseModel):
    status: str
    version: str


class DatasetInfo(BaseModel):
    id: int
    filename: str
    rows: int
    columns: int
    column_names: list[str]

class ValidationSettings(BaseModel):
    required_columns: list[str] = Field(default_factory=list)
    numeric_columns: list[str] = Field(default_factory=list)

class MissingSettings(BaseModel):
    enabled: bool = True
    method: str = "zero"

class OutlierSettings(BaseModel):
    enabled: bool = False
    columns: list[str] = Field(default_factory=list)
    method: str = "iqr"
    threshold: float = 1.5

class ProcessingSettings(BaseModel):
    remove_duplicates: bool = True
    missing: MissingSettings = Field(default_factory=MissingSettings)
    outliers: OutlierSettings = Field(default_factory=OutlierSettings)

class ProcessConfig(BaseModel):
    validation: ValidationSettings = Field(default_factory=ValidationSettings)
    processing: ProcessingSettings = Field(default_factory=ProcessingSettings)

class ProcessingReport(BaseModel):
    validation_rows_removed: int
    cleaning_report: dict


class UploadInfo(BaseModel):
    filename: str
    rows: int
    columns: int
    column_names: list[str]


class DataResponse(BaseModel):
    data: list[dict]
    total_rows: int


class FilterOptions(BaseModel):
    categories: list[str]
    products: list[str]
    min_month: str | None
    max_month: str | None


class SalesRow(BaseModel):
    id: int
    month: str
    product: str
    category: str
    units_sold: float
    unit_price: float
    revenue: float
    cost: float


class SummaryResponse(BaseModel):
    records: int
    total_revenue: float
    total_cost: float
    total_profit: float
    profit_margin_pct: float
    total_units: int


class CategoryRow(BaseModel):
    category: str
    revenue: float
    cost: float
    profit: float
    units_sold: float


class MonthlyRow(BaseModel):
    month: str
    revenue: float
    cost: float
    profit: float
    units_sold: int
    rolling_revenue: float
    rolling_profit: float


class ProductRow(BaseModel):
    product: str
    category: str
    value: float
