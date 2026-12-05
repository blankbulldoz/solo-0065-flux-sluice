"""矩渠 Flux Sluice 独立自动验收套件。

本包只依赖 Python 标准库与被测系统 ``fluxsluice`` 的公开 HTTP 接口
（``/sluice/v1/``），不导入求解器或证据模块来给自己当裁判：

* :mod:`acceptance.oracle` 用小整数网络的全量枚举建立独立最优值、
  全部最小割与全部最优流参照；
* :mod:`acceptance.cases` 定义可复算的固定网络与专项覆盖要求；
* :mod:`acceptance.runner` 经回环 HTTP 驱动公开接口，逐项核对
  最优值、割方向、逐边守恒、回放帧的带符号动作重建，以及
  真/伪证书在独立判定与公开 ``/verify`` 之间的结论一致性；
* :mod:`acceptance.cli` 是命令行入口。

运行：

    python3 -m acceptance
    python3 acceptance/run_acceptance.py
    sh acceptance/run.sh

结果（含每个网络的输入、参照与观测）写入 ``acceptance-results/``。
"""

__version__ = "1.0.0"
