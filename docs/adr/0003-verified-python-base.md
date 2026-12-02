# ADR-0003：使用已验证的Python3.12固定基础镜像

日期：2026-10-15｜状态：S1已采用；完整服务依赖仍需各阶段验证

## 背景与决定

Docker Linux Engine/API1.56已可用。原候选Python3.11镜像首次构建在Docker Hub auth连接超时；本机已有Python3.12镜像，实际执行`python --version`为3.12.13。它满足当前固定工具的标准库需求，故S1使用其已核查内容地址，记录在[base-image.json](../../deploy/base-image.json)。这属于实施版本选择，不改变市场、模型、任务语义或部署范围。

固定工具实际在该Linux/amd64镜像内运行，其六项指标/规则完整结果与本机同快照参考计算一致；不能据此宣称LangGraph/DeepSeek/数据服务的全部依赖已兼容。S2/S4仍需锁定并实际验证服务依赖。

## 两种构建入口

- `Dockerfile.tools`只复制生产固定工具包；`Dockerfile.probe`另外复制固定实验包，实验入口不加入生产工具注册表。两者使用同一基础digest。
- Dockerfile构建受注册表元数据网络影响时，可运行`python scripts/build_tool_images.py`。该路径只使用已存在且ID/平台匹配的本机base，向带唯一归属标签的**未启动**容器复制确定的源码tar，commit为项目镜像后删除并确认构建容器不存在；记录源码hash、base与新镜像ID。不会修改Docker全局代理/镜像源。
- 只重建实验镜像用`--target probe`；实际SDK执行传固定image ID，标签只用于定位构建结果。

两路径可能因构建元数据产生不同镜像ID，必须记录实际运行的ID及源码hash；不能以标签相同推定镜像相同。离线commit方法不是完全复现Dockerfile层元数据的保证。

## 验证入口的修订

验证脚本先在项目`.cache`编译，再运行确定的二进制，避免把临时`go run`路径和编译等待混入容器执行。已准备的Go依赖在验证时使用`GOPROXY=off`，保留checksum校验；依赖更新需单独准备，不能用网络等待拖住隔离实验。

相关失败记录与通过记录都保留在`artifacts/validation/`；只有实际容器退出/删除和结果核对通过才记成功。
