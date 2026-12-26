from pyspark.sql.types import StringType, StructField, StructType

from .columns import COLUMNS

# Every source column is read as a string, so Bronze holds exactly what CMS published and
# the 3 GB read skips inferSchema's second pass. transforms.to_silver does the casting.
RAW_SCHEMAS = {
    dataset: StructType([StructField(name, StringType(), True) for name in names])
    for dataset, names in COLUMNS.items()
}

SILVER_CASTS = {
    "Tot_Benes":           "int",
    # Fractional: drug units are billed in parts (13642.5). An integer cast loses them.
    "Tot_Srvcs":           "decimal(18,2)",
    "Tot_Bene_Day_Srvcs":  "long",
    "Avg_Sbmtd_Chrg":      "double",
    "Avg_Mdcr_Alowd_Amt":  "double",
    "Avg_Mdcr_Pymt_Amt":   "double",
    "Avg_Mdcr_Stdzd_Amt":  "double",
}
