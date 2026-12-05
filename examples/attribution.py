"""子组合归因验收的独立入口。

覆盖任务要求的两组场景：

1. 三个串联瓶颈（任意一个或两个编辑都无增益，三处一起才增流），
   外加一个不影响结果的 decoy 编辑；只有找到并核对三组合后才把全量增流
   归给这三条边；交换编辑顺序结论不变。
2. 一组共享通道：两个单边各增流、合用争夺同一段通道容量（交互量为负，
   展示替代）；并用一次预算耗尽的调用证明已列证据仍可凭图地址复算。

运行：

    python3 -m examples.attribution
"""

import json
from tempfile import TemporaryDirectory

from .requests import running
from .walk import attribution as attribution_workflow


def main():
    with TemporaryDirectory() as directory, running(directory) as client:
        note = attribution_workflow(client)
    print(json.dumps({"workflow": "attribution", "result": note}, ensure_ascii=False))


if __name__ == "__main__":
    main()
