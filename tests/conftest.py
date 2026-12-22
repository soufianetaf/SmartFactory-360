import os
import sys
from pathlib import Path

import pytest
from pyspark.sql import SparkSession

os.environ["PYSPARK_PYTHON"] = sys.executable

if sys.platform == "win32":
    # Java échoue sur certains dossiers TEMP de Windows (« Invalid argument: connect »)
    dossier_java = Path(__file__).parents[1] / ".pytest_cache" / "java"
    dossier_java.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("JAVA_TOOL_OPTIONS", f'"-Djdk.net.unixdomain.tmpdir={dossier_java}"')


@pytest.fixture(scope="session")
def spark():
    session = (SparkSession.builder.master("local[2]").appName("tests-sf360")
               .config("spark.sql.shuffle.partitions", "1")
               .config("spark.sql.codegen.wholeStage", "false")
               .config("spark.sql.session.timeZone", "UTC")
               .config("spark.ui.enabled", "false")
               .config("spark.driver.host", "127.0.0.1")
               .getOrCreate())
    yield session
    session.stop()
