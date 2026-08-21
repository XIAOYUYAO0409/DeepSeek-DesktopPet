# 大肥鱼余额监控桌面宠物 (DeepSeek-DesktopPet)

<p align="center">
  <img src="img-Assets/大肥鱼默认静态图.png" width="180" alt="大肥鱼默认状态">
</p>

一只住在桌面角落的圆润胖鱼，专门替你盯着 DeepSeek 的 API 余额。

## 功能
- 透明无边框飘窗，大肥鱼常驻桌面
- 空闲时随机播放：晃动待机 / 吃白饭 / 记小本本 / 思考疑惑
- 连续点击 5 下以上触发生气跺脚
- 每 30 秒轮询 DeepSeek 余额，余额变化即随机表演反应动画
- 喂饭机制：点击加一碗米，碗空不再播吃白饭
- 设置项：大肥鱼尺寸 0.5x-1.5x 缩放、API Key 加密保存
- 系统托盘常驻
- 隐私保障：API Key 仅在本机加密保存，仅用于调用 DeepSeek 官方余额接口，**不会上传到其他任何服务器**，使用者可放心

## 技术栈
Python + PySide6 (Qt)，PyInstaller 单文件打包（约 40MB）。

## 运行与打包
    pip install -r requirements.txt
    python desktop_pet.py
    pyinstaller 大肥鱼桌面宠物0.6.1.spec --noconfirm

## 素材
所有运行时素材放在 img-Assets/ 目录。

## 动画演示

| 动画 | 名称 | 触发方式 |
| :---: | --- | --- |
| <img src="img-Assets/晃动待机.gif" width="200"> | 晃动待机 | 空闲随机播放 |
| <img src="img-Assets/吃大米饭.gif" width="200"> | 吃大米饭 | 空闲随机播放（需有米） |
| <img src="img-Assets/记小本本.gif" width="200"> | 记小本本 | 空闲随机 / 余额变化 |
| <img src="img-Assets/思考疑惑.gif" width="200"> | 思考疑惑 | 空闲随机 / 余额变化 |
| <img src="img-Assets/生气跺脚.gif" width="200"> | 生气跺脚 | 连续点击 5 下以上 |

> 所有动画素材取自 `img-Assets/`，仓库内直接引用，无需外链。

## License
MIT，详见 LICENSE 文件。
