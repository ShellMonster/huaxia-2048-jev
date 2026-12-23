# 华夏帝王谱 · 2048（Local Expectimax + TypeSafe Jev Demo）

> **在线试玩（GitHub Pages）**：[https://shellmonster.github.io/huaxia-2048-jev/](https://shellmonster.github.io/huaxia-2048-jev/)  
> （线上版开箱即玩并内置「本地国师」Expectimax；接入无 CORS / 内网 Jev 服务请克隆到本地运行 `python3 server.py`）

一个开箱即玩的 **2048 合成演示项目**，用来直观体验和对比三种 AI 决策方式：

1. **本地国师（Expectimax）** — 零依赖纯前端 **65,536 查找表 + 双 `Uint32` 位棋盘 + 零 GC 置换表**，`nneonneo` 经典启发式，免 API Key 开箱即玩。
2. **Jev 决策（`/v1/systemone`）** — 接入 TypeSafe AI 的「System One」判别式概率决策模型，实时展示四方向 **校准概率分布、置信度、耗时与 Token 消耗**。
3. **LLM 对照（`/v1/chat/completions`）** — 可切换普通 OpenAI 兼容大模型，和 Jev / 本地搜索同屏对比速度与策略。

棋盘本身没有数字，而是从 **夏桀** 一路合成至 **唐太宗（2048）→ 秦始皇（4096）→ 轩辕黄帝（8192）→ 伏羲（16384）→ 盘古（32768）** 的 15 位华夏帝王与创世神话工笔重彩立绘。

![华夏帝王谱实机预览](docs/preview.webp)

---

## 快速开始

### 方式 1：只玩游戏 / 看本地 Expectimax（零安装）

直接双击打开 `index.html` 即可游玩，点击右侧栏 **「国师推演 → 自动代打」** 即可体验本地搜索算法。

### 方式 2：启动本地同源代理（接入 Jev / LLM，推荐）

仅依赖 Python 3 标准库，无第三方包：

```bash
python3 server.py
# 浏览器访问 http://127.0.0.1:8765
```

接入 TypeSafe 官方 Jev API 或任何兼容 `POST /v1/systemone` 的网关：

```bash
JEV_UPSTREAM=https://api.typesafe.ai/v1 \
TYPESAFE_API_KEY=your_api_key \
JEV_MODEL=jev-latest \
python3 server.py
```

也支持在页面右侧 **「实验配置 · 盘面编码与 Jev 接口」** 里直接修改 Upstream Base URL / Model / Key，并提供一键连通性测试。

> **安全提示**：`server.py` 仅设计为 **本地 `127.0.0.1` 演示代理**，不含鉴权，请勿直接 `--host 0.0.0.0` 暴露到公网。

---

## 技术亮点与实测对比

| 引擎 | 核心技术 | 实测表现 | 平均耗时 |
| --- | --- | --- | --- |
| **本地国师（Expectimax）** | 65,536 行预计算 LUT + 双 `Uint32` 位棋盘 + `131,072` 槽零 GC 置换表 + 概率剪枝 + `nneonneo` 启发式（自适应 3/4/5 层） | 实测连续 3 局：`2048` / `4096` / `8192` / **`16384`（伏羲）全部 `3/3`（100%）**，最高功绩 **`376,476`** | `~1.47–1.62 ms/步`（峰值 `≤ 22ms`） |
| **Jev（`jev-1.14.0`）** | `POST /v1/systemone` `choice` 原语 + 紧凑盘面编码 + 合法步过滤 + Keep-Alive 长连接复用 | 15 个中后期局面：与 Expectimax Top-1 一致 **53%**、Top-2 一致 **73%**（单步直觉偏好明显） | `~210–320 ms/步` |
| **LLM 对照** | `POST /v1/chat/completions` JSON 输出 | 视具体模型而定，适合感受决策延迟差异 | 秒级 |

### Jev `/v1/systemone` 请求示例

```json
{
  "model": "jev-latest",
  "state": "2048 BL corner:[[2,2,0,0],[4,0,0,0],[8,4,2,0],[16,8,4,2]] legal:up/down/left/right e=7 c=1 m=-12 s=-18",
  "questions": {
    "next_move": {
      "type": "choice",
      "instructions": "Best legal move (BL lock, merge, keep empty)",
      "criteria": { "up": "", "down": "", "left": "", "right": "" }
    }
  }
}
```

### 目录结构

```text
.
├── index.html          # 游戏 UI + Expectimax 位棋盘引擎 + Jev/LLM 适配器
├── server.py           # 零依赖 Python 静态服务 + Keep-Alive 同源代理
├── assets/emperors/    # 15 位帝王/神话 384x384 WebP 立绘（t01.webp ~ t15.webp，总计 ~615 KB）
├── docs/preview.webp   # 实机界面预览（~111 KB）
├── .gitignore
└── LICENSE             # MIT
```

## 操作说明

- **键盘**：`↑↓←→` 或 `WASD` 移动，`Z` 悔棋（最多 10 步），`R` 新开一局，`Esc` 关闭图鉴/抽屉
- **触屏 / 鼠标**：在棋盘内滑动即可合并
- **AI 控制**：`自动代打 / 暂停`、`单步推演`、4 档速度（极速模式下跳过过渡动画并节流存档）
- **其他**：支持切换锁角策略、盘面编码（2 的幂 / 阶位指数 / Markdown 表格）、战术特征开关与纯模型模式（关闭兜底）

## 许可

代码采用 [MIT License](LICENSE) 开源。帝王立绘为 AI 生成演示素材。
