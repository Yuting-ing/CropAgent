
import numpy as np
import pandas as pd
import matplotlib
import sklearn
import rasterio


def main():
    print("CropAgent 环境检查")
    print("-" * 40)

    print("NumPy:", np.__version__)
    print("Pandas:", pd.__version__)
    print("Matplotlib:", matplotlib.__version__)
    print("Scikit-learn:", sklearn.__version__)
    print("Rasterio:", rasterio.__version__)

    print("-" * 40)
    print("所有基础依赖导入成功！")


if __name__ == "__main__":
    main()
