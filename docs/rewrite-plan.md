# Wiithon 重写计划：Python 3/GTK3 → Rust + GTK4/libadwaita

> 状态：**架构与计划（本轮不实施功能）**
> 基线：git tag `baseline-py3-gtk3`（commit `1742a9a`），分支 `main`
> 集成分支：`rewrite`
> 本文是可并行拆分的执行契约。所有跨会话接口以本文第 2 章为准；接口变更须由集成会话合并。

---

## 0. 结论摘要

- 采用 **Cargo workspace + 9 个 crate** 的渐进式替换：先替换无 UI 的核心（领域/DB/设备/WBFS/媒体/任务），再让 CLI 与 Python 版并存做差分验证，最后替换 GUI 与打包。
- **CLI 行为优先冻结**：参数、输出结构、退出码、交互提示、文件名规则全部保留，作为回归基线。
- 外部 C 二进制（libwbfs wrapper、wbfs_file、wwt、unrar）**先按子进程适配，再逐个替换为库调用**；替换期间用同一套 trait 隔离。
- SQLite 采用 **一次性导入 + 版本化迁移**（`PRAGMA user_version`），旧库只读备份，绝不原地改写旧文件。
- 并发模型：GTK 主线程只碰 UI；所有 I/O 走有界 worker 池；**同一分区写入串行**（分区级写锁）；进度/取消统一为 `ProgressEvent` + `CancelToken`。
- 每个会话一个 git worktree + 一个 `rewrite/<area>` 分支，禁止直接提交 `rewrite`。

---

## 1. 现状盘点

### 1.1 代码地图（8,632 行 Python）

| 文件 | 行数 | 职责 | 重写目标 |
|---|---:|---|---|
| `wiithon.py` | 141 | 入口：单实例检测、getopt 解析、GUI/CLI 分派、`--pause` | `wiithon` bin |
| `config.py` | 138 | 路径常量、外部二进制路径、DB 版本、分隔符 | `wiithon-core::paths` |
| `util.py` | 827 | 子进程封装、SQLAlchemy 引擎、HTTP 下载、PNG 检测、i18n、glob、RAR 清理、WiiTDB 会话 | 拆到 `system`/`gametdb`/`core` |
| `core.py` | 482 | 领域操作：同步分区/游戏、增删改、提取、克隆、封面/盘面、RAR、格式转换 | `wiithon-core` + `wbfs` + `disc` |
| `cli.py` | 521 | 12 种动作、分区/游戏选择、表格输出、批量添加、DVD 安装 | `wiithon-cli` |
| `gui.py` | 2,775 | Glade 主窗口、列表/搜索/工具栏/右键菜单/WiiTDB 面板/偏好/进度 | `wiithon-gui` |
| `trabajo.py` | 718 | 任务模型、16 种任务、优先级、回调式进度 | `wiithon-tasks` |
| `pool.py` | 73 | 朴素线程池（Queue + 轮询） | `wiithon-tasks::pool` |
| `preferencias.py` | 491 | 偏好键定义、默认值、动态生成 GTK2 控件 | `wiithon-db::prefs` + GUI 偏好页 |
| `wiitdb_schema.py` | 500 | SQLAlchemy ORM（13 张表） | `wiithon-db::schema` |
| `wiitdb_xml.py` | 450 | libxml2 SAX-ish 遍历导入 `wiitdb.zip` | `wiithon-gametdb::import` |
| `gi_compat.py` | 328 | GTK2/GTK3 兼容层（本轮迁移产物） | 删除 |
| `conversor.py` / `extraer.py` | 111 / 85 | GTK 对话框动作 | `wiithon-gui::dialogs` |
| `builder_wrapper.py` | 57 | Glade builder → 属性映射 | 由 `gtk4::Builder` + `#[template]` 取代 |
| `textview_custom.py` / `informacion_gui.py` / `fila_treeview.py` / `animar.py` | 227 / 103 / 26 / 55 | GTK 展示辅助 | GUI 内部实现 |
| `selector_ficheros.py` | 57 | 文件选择器 | GUI 内部实现 |
| `estadistica.py` | 218 | 数值统计（GUI 展示用） | 按需保留/删除 |
| `test.py` | 186 | 手工调试脚本（大量 `if False`） | 不迁移 |
| `libwbfs_binding/` | C | `wiithon_wrapper`：ls/df/add/rm/extract/clonar/rename/format | `wiithon-wbfs`（FFI） |
| `wbfs_file_2.9/`, `wiimms-wbfs-tool/`, `unrar-nonfree/` | C | 格式转换与 RAR 解包二进制 | `wiithon-disc` 适配器 |
| `recursos/glade/wiithon.ui` | 1,940 | GTK3 Glade 界面 | GTK4 Blueprint/代码重建 |

### 1.2 运行时结构

```
wiithon.py
 ├─ Preferencias (SQLite: preferencias 表，启动时逐项 "get or insert 默认值")
 ├─ WiithonCORE (无状态门面，直接调用外部命令 + 全局 SQLAlchemy session)
 ├─ WiithonCLI            (无 GUI 参数时)
 └─ WiithonGUI            (无参数时)
     ├─ PoolTrabajo (Thread + Pool, 16 worker, 回调集合)
     │   └─ 每个任务内部再 spawn poolBash（封面/WiiTDB 辅助任务）
     └─ gtk.main()
```

要点：
- 全局模块级 DB session（`util.getSesionBDD`）在 GUI/CLI 共用，跨线程靠 `check_same_thread=False`。
- 所有磁盘操作 = 拼 shell 字符串后 `subprocess.call(shell=True)`，输出写 `~/.wiithon/logs/proceso.log`。
- 进度只能拿到"开始/结束"，无中间百分比；取消靠 `KeyboardInterrupt`/线程中断标志。

### 1.3 数据模型（SQLite v7）

数据库文件：`~/.wiithon/bdd/wiithon_db_ver-7.db`；启动时删除 v1–v6 旧文件。

| 表 | 关键列 | 约束/关系 |
|---|---|---|
| `preferencias` | `id`, `campo`, `valor`, `tipo` | `campo` 唯一 |
| `particion` | `idParticion`, `device`, `tipo`, `usado`, `libre`, `total`, `fabricante` | `device` 唯一 |
| `juego` | `idJuego`, `idgame`, `title`, `size`, `idParticion` | FK → `particion`，级联在应用层手工删除 |
| `juego_wiitdb` | `idJuegoWIITDB`, `idgame`(唯一), `name`, `region`, `developer`, `publisher`, `fecha_lanzamiento`, `wifi_players`, `input_players`, `idRatingType`, `idRatingValue` | 1:1 rating |
| `juego_descripcion` | `idDescripcion`, `idJuegoWIITDB`, `lang`, `title`, `synopsis` | (`idJuegoWIITDB`,`lang`) 唯一 |
| `rom` | `idRom`, `idJuegoWIITDB`, `version`, `name`, `size`, `crc`, `md5`, `sha1` | 1:N |
| `genero` / `rel_juego_genero` | `idGenero`, `nombre` | N:M |
| `accesorio` / `rel_accesorio_juego_obligatorio` / `rel_accesorio_juego_opcional` | `idAccesorio`, `nombre`, `descripcion` | N:M |
| `online_features` / `rel_online_features_juego` | `idFeature`, `valor` | N:M |
| `rating_type` / `rating_value` / `rating_content` / `rel_rating_content_juego` | `idRatingType`, `tipo`, `valor` | N:M |
| `companie` | `idCompanie`, `code`, `name` | `code` 唯一（当前导入代码未实际使用） |

业务规则：
- `juego.size` 单位 GB（libwbfs `WBFS_GameSize` 返回 `wbfs_sec_sz/GB_SIZE*sectors`）。
- `particion.usado/libre/total` 从 wrapper `df` 输出解析（字符串去掉 `G`，逗号转点）。
- 每次"同步"是**全量重建**：先删该分区所有游戏，再插入；分区列表变化时删除不再存在的分区与游戏。
- 游戏按 `title.lower()` 升序排序（CLI）。

### 1.4 外部依赖

**随仓库编译的 C 二进制**（`Makefile` / Arch PKGBUILD 构建）：

| 二进制 | 源 | 调用方式 | 输出协议 |
|---|---|---|---|
| `wiithon_wrapper` | `libwbfs_binding/`（libwbfs） | `-p <dev> ls\|df\|add\|rm\|extract\|clonar\|rename\|rename_idgame\|formatear\|check` | `idgame;@;title;@;size`，`df`: `usado;@;libre;@;total` |
| `wiithon_wbfs_file` | `wbfs_file_2.9/` | `-f <dev> add_wbfs <f>`；`<dev> extract_wbfs <id> . <-l...>`；`<f> convert <out>` | 文本状态 + 退出码 |
| `wiithon_wwt` | `wiimms-wbfs-tool/` | `-qP ADD -p <dev> <f>`；`EXTRACT -qP -p <dev> -oW <id>` | 文本 + 退出码 |
| `wiithon_wdf2iso` / `wiithon_iso2wdf` | `wiimms-wbfs-tool/` | `-oP <in> -d <out>` | 文本 + 退出码 |
| `wiithon_unrar` | `unrar-nonfree/` | `lt <rar>`（列表）、`e <rar> "*<iso>"` | 文本 + 退出码 |

**系统命令**：`udevadm`、`file`、`df`、`head`、`dd`、`mkdosfs`（wrapper 内部 `system()`）、`umount`、`mogrify`（ImageMagick）、`wget`、`unzip`、`ps`、`xdg-open`。

**网络**：`https://www.gametdb.com/wiitdb.zip`（WiiTDB 数据，也是 `?ID=<id>` 单游戏更新入口）；`art.gametdb.com`、`wiiboxart.com`、`boxart.rowdyruff.net`、`wiiboxart.t35.com` 的封面/盘面 URL 列表（存在偏好 `PROVIDER_COVERS`/`PROVIDER_DISCS`，按封面类型取不同子区间偏移：普通 0、3D 16、全图 34；盘面原版 0、自定义 16）。

**资源**：Glade UI、图标、配件图、内置修正封面（`recursos/caratulas_fix`、`discos_fix`）、15 种语言的 `.po`。

### 1.5 必须保留的行为契约

#### CLI 参数（`getopt "hlferdimvp:g:a:w:"`）

| 参数 | 语义 |
|---|---|
| `-h/--help` | 打印 `AYUDA_CLI` 长文本 |
| `-l/--ls` | 列出所选分区游戏 + 空间 |
| `-f/--format` | 把 FAT32 分区格式化为 WBFS |
| `-e/--extract` | 提取单个游戏（交互选择或 `-g`） |
| `-r/--rename` | 重命名单个游戏标题 |
| `-d/--delete` | 删除单个游戏 |
| `-i/--install` | 从 DVD 读盘 `dd` 成 ISO 再加入 |
| `-m/--massive` | 递归当前目录添加 `*.rar/*.iso/*.wbfs/*.wdf` |
| `-a/--add <f>` | 添加文件/通配符/目录 |
| `--covers` / `--discs` | 下载全部封面/盘面并复制到当前目录 |
| `-v/--version` | `Wiithon version X (rev Y)` |
| `-p/--partition <dev>` | 显式指定设备 |
| `-g/--game <id>` | 显式指定 6 位 IDGAME |
| `-w/--work <dir>` | 切换工作目录 |
| `--pause` | 结束前等待按键 |

行为细节：
- 没有任何"非文件参数"时进入 GUI；文件参数（`.iso/.rar/.wbfs/.wdf` 或目录）不改变 GUI 判定，但会作为待添加项。
- 无动作时退出码 0；`getopt` 错误打印提示后退出 0；用户中断打印提示后退出 0。
- 分区选择：0 个 → 提示"未找到有效分区"；1 个 → 自动；多个 → 交互编号菜单，最后一项"退出"抛 `AssertionError`。
- 游戏选择：`-g` 精确匹配，否则列编号交互。
- 列表格式：`IDGAME\tTITULO\tx.xx GB\t SI/NO`，每 21 行暂停一次；标题列宽 55（带序号时 40）。
- 提取文件名：ISO = 标题把空格/`/`/`:` 替换为 `_` + `.iso`（由 C wrapper 完成）；WBFS 输出按偏好 `FORMATO_WBFS_SALIDA`（`-l f0/f1/f2`、`-l d0/d1/d2` 六种）；WDF = `TITLE [IDGAME].wdf`。
- RAR 流程：`unrar lt` 找第一个 `.iso` → 检查目标存在/覆盖偏好 → 检查 ≥ 4,693,504 KiB 空间 → `unrar e` → 添加 → 依偏好删除 ISO / 删除 RAR（含 `.r00`…`.r99` 分卷）。
- 添加失败/成功判定完全依赖外部进程退出码；`add` 输出 `YA_ESTA_EN_DISCO` 视为失败。
- 版本号读取 `doc/VERSION` + `doc/REVISION`，经 Python 脚本换算为 `1.31-514`。
- 单实例：扫描 `ps` 找同名进程；本轮改为 `flock`（见 2.5），但用户可见提示文案保持一致。
- 源码目录含 `.bzr` 时拒绝启动并提示"安装后运行"。

#### 偏好键（必须 1:1 迁移）

`device_seleccionado`, `idgame_seleccionado`, `ruta_anadir`, `ruta_anadir_directorio`, `ruta_extraer_iso`, `ruta_copiar_caratulas`, `ruta_copiar_discos`, `tipo_caratula`, `tipo_disc_art`, `APPLICATION_LANGUAGE`, `ruta_extraer_rar`, `NUM_HILOS`, `ORDEN_INICIAL`, `COMANDO_ABRIR_CARPETA`, `COMANDO_ABRIR_WEB`, `ADVERTENCIA_ACTUALIZAR_WIITDB`, `ADVERTENCIA_NO_WBFS`, `init_minimize`, `rar_overwrite_iso`, `rar_preguntar_borrar_iso`, `rar_preguntar_borrar_rar`, `proponer_nombre`, `DESTINO_ARRASTRE`, `FORMATO_WBFS_SALIDA`, `COLOR_BACKGROUND1..3`, `COLOR_FOREGROUND1..3`, `URL_ZIP_WIITDB`, `FORMATO_FECHA_WIITDB`, `FORMATO_FECHA_CORTA_WIITDB`, `FORMATO_FECHA_DESCONOCIDA`, `LANG_PRINCIPAL`, `LANG_SECUNDARIO`, `USER_WIITDB`, `PASS_WIITDB`, `WIDTH_COVERS`, `HEIGHT_COVERS`, `WIDTH_DISCS`, `HEIGHT_DISCS`, `PROVIDER_COVERS`, `PROVIDER_DISCS`, `BUSCAR_URL_{GOOGLE,WIKIPEDIA,YOUTUBE,IGN,GAMESPOT,VGCHARTZ}`。

#### 任务类型（GUI 队列）

`ANADIR, EXTRAER, CLONAR, DESCARGA_CARATULA, DESCARGA_DISCO, COPIAR_CARATULA, COPIAR_DISCO, RECORRER_DIRECTORIO, DESCOMPRIMIR_RAR, ACTUALIZAR_WIITDB, EDITAR_JUEGO_WIITDB, VER_URL, CONVERSION_ISO_WBFS, CONVERSION_ISO_WDF, CONVERSION_WBFS_ISO, CONVERSION_WDF_ISO`；优先级 `ALTA/BAJA`（ALTA 可插队，但不能抢占运行中任务）。

### 1.6 已知缺陷（重写时修复，不保留怪异行为）

1. 全量 `ps` 扫描单实例检测 → `flock`。
2. 分区/游戏"先删后插"无事务边界，中途失败会丢列表 → 单事务 + upsert。
3. 提取/添加把整个进程 CWD 当输出目录（`os.chdir` 全局副作用）→ 显式目标路径。
4. 封面 URL 仅 `http.client`（不支持 HTTPS/代理/重定向）→ 统一 HTTP 客户端 + 代理。
5. `Juego.__init__` 重载、`assert` 做控制流、`except: pass` 大量存在 → Rust `Result`。
6. 进度只有开始/结束，取消无法终止子进程 → 进程组终止 + 分段进度。
7. 线程池忙等（0.5s 轮询）→ 有界 channel + 条件变量。
8. 游戏规模（数千）下 Python 列表/字典搜索 O(n) → SQL 索引 + 预加载模型。

---

## 2. Rust 架构设计

### 2.1 Workspace 与 crate 划分

```
wiithon/                       # workspace root（同时是 v2 bin crate）
├── Cargo.toml                 # [workspace] members + 共享 lint/profile
├── rust-toolchain.toml        # 固定 stable
├── deny.toml
├── crates/
│   ├── wiithon-core/          # 领域类型、ID 校验、错误、路径、i18n、日志
│   ├── wiithon-db/            # rusqlite 连接池、schema、迁移、仓储、旧库导入
│   ├── wiithon-wbfs/          # WbfsBackend trait + libwbfs FFI 实现
│   ├── wiithon-disc/          # 格式探测、转换、RAR、命名规则
│   ├── wiithon-gametdb/       # WiiTDB XML 导入、封面/盘面提供者、HTTP
│   ├── wiithon-system/        # 分区枚举、空间、外部进程、单实例锁
│   ├── wiithon-tasks/         # 任务模型、调度、进度、取消、分区写锁
│   ├── wiithon-cli/           # clap + 命令实现 + 文本渲染
│   └── wiithon-gui/           # GTK4/libadwaita（feature = "gui"）
├── crates/libwbfs-sys/        # bindgen 绑定 + 构建脚本（编译 bundled C）
├── xtask/                     # fixture 生成、打包、迁移检查
└── tests/fixtures/            # 见第 4 章
```

依赖方向（箭头 = 依赖）：

```
                         ┌──────────────┐
                         │ wiithon-core │
                         └──────┬───────┘
        ┌───────────┬───────────┼───────────┬────────────┬─────────────┐
        ▼           ▼           ▼           ▼            ▼             ▼
   wiithon-db  wiithon-wbfs wiithon-disc wiithon-system wiithon-gametdb
        │           │           │           │            │
        │      libwbfs-sys      │           │            │
        └───────────┴───────────┴─────┬─────┴────────────┘
                                      ▼
                               wiithon-tasks
                                      │
                    ┌─────────────────┴─────────────────┐
                    ▼                                   ▼
               wiithon-cli                        wiithon-gui
                    └─────────────────┬─────────────────┘
                                      ▼
                                wiithon (bin)
```

约束：
- `wiithon-core` 不依赖任何 I/O crate（除 `std`、`thiserror`、`serde`、`tracing`）。
- `wiithon-gui` 只能通过 `wiithon-tasks` + 仓储 trait 触达业务，禁止直接 `rusqlite`/外部进程。
- `wiithon-cli` 不链接 GTK；`--no-default-features` 可在无 GTK 环境构建与测试。
- 外部二进制适配器只出现在 `wiithon-wbfs`/`wiithon-disc`/`wiithon-system` 内部，其他 crate 看不到命令字符串。

### 2.2 核心类型（`wiithon-core`）

```rust
pub struct GameId(String);          // 6 位 [A-Z0-9]，TryFrom<&str>
pub struct Title(String);           // UTF-8，<= 0x80 字节；提供 truncate_on_char_boundary
pub struct DevicePath(PathBuf);     // 规范化 /dev/*

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum PartitionKind { Wbfs, Fat32, Dvd }

pub struct Partition { pub id: PartitionId, pub device: DevicePath, pub kind: PartitionKind,
                       pub used_gb: f64, pub free_gb: f64, pub total_gb: f64, pub vendor: String }
pub struct Game { pub id: GameId, pub title: Title, pub size_gb: f64, pub partition: PartitionId }

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum CoverKind { Normal, Full3d, Full }
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum DiscArtKind { Original, Custom }

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum DiscFormat { Iso, Wbfs, Wdf }

pub struct DiskSpace { pub used_gb: f64, pub free_gb: f64, pub total_gb: f64 }

pub trait Clock: Send + Sync { fn now(&self) -> SystemTime; }  // 便于测试超时逻辑
```

偏好访问统一为强类型 view，而非字符串键散落：

```rust
pub struct Preferences { /* 每个键一个字段，含默认值 */ }
impl Preferences {
    pub fn language(&self) -> &str;
    pub fn thread_count(&self) -> usize;       // NUM_HILOS，clamp 1..=64
    pub fn cover_providers(&self) -> Vec<String>;
    pub fn wbfs_output_format(&self) -> WbfsOutputLayout;
    pub fn proxy(&self) -> Option<Url>;
}
```

### 2.3 核心 trait

```rust
// wiithon-wbfs
pub trait WbfsBackend: Send + Sync {
    fn list(&self, part: &DevicePath) -> Result<Vec<RawGameEntry>>;
    fn df(&self, part: &DevicePath) -> Result<DiskSpace>;
    fn add(&self, part: &DevicePath, iso: &Path, ctx: &TaskContext) -> Result<AddOutcome>;
    fn remove(&self, part: &DevicePath, id: &GameId) -> Result<()>;
    fn extract(&self, part: &DevicePath, id: &GameId, dest: &Path, ctx: &TaskContext) -> Result<PathBuf>;
    fn clone_to(&self, src: &DevicePath, id: &GameId, dst: &DevicePath, ctx: &TaskContext) -> Result<()>;
    fn rename(&self, part: &DevicePath, id: &GameId, new_title: &Title) -> Result<()>;
    fn rename_id(&self, part: &DevicePath, id: &GameId, new_id: &GameId) -> Result<()>;
    fn format(&self, part: &DevicePath, ctx: &TaskContext) -> Result<()>;
    fn check(&self, part: &DevicePath, id: &GameId) -> Result<bool>;
}

// 首实现：SubprocessWbfs（包装现有 wiithon_wrapper，保证 M2 可先跑通）
// 次实现：FfiWbfs（libwbfs-sys 直接调用，提供真实进度回调）

// wiithon-disc
pub trait DiscTool: Send + Sync {
    fn probe(&self, path: &Path) -> Result<Option<DiscFormat>>;
    fn magic_id(&self, path: &Path, fmt: DiscFormat) -> Result<Option<GameId>>;
    fn add(&self, fmt: DiscFormat, part: &DevicePath, src: &Path, ctx: &TaskContext) -> Result<()>;
    fn extract(&self, fmt: DiscFormat, part: &DevicePath, id: &GameId, layout: &WbfsOutputLayout,
               dest: &Path, ctx: &TaskContext) -> Result<PathBuf>;
    fn convert(&self, from: DiscFormat, to: DiscFormat, src: &Path, out: &Path,
               ctx: &TaskContext) -> Result<()>;
}

pub trait Archive: Send + Sync {                 // RAR
    fn first_iso_name(&self, rar: &Path) -> Result<Option<String>>;
    fn extract_iso(&self, rar: &Path, iso_name: &str, dest: &Path, ctx: &TaskContext) -> Result<PathBuf>;
    fn delete_multipart(&self, rar: &Path) -> Result<()>;
}

// wiithon-gametdb
pub trait MetadataSource: Send + Sync {
    fn fetch_zip(&self, url: Option<&GameId>, ctx: &TaskContext) -> Result<PathBuf>;
    fn import_zip(&self, zip: &Path, filter: ImportFilter, sink: &mut dyn FnMut(TdbGame)) -> Result<ImportStats>;
}
pub trait CoverProvider: Send + Sync {
    fn fetch(&self, id: &GameId, kind: CoverKind) -> Result<Vec<u8>>;
    fn fetch_disc(&self, id: &GameId, kind: DiscArtKind) -> Result<Vec<u8>>;
}

// wiithon-system
pub trait PartitionScanner: Send + Sync {
    fn scan(&self, kind: ScanKind) -> Result<Vec<Partition>>;
}
pub trait ProcessRunner: Send + Sync {           // 可注入，测试不需要真进程
    fn run(&self, program: &Path, args: &[OsString], opts: RunOptions, ctx: &TaskContext) -> Result<Output>;
}

// wiithon-tasks
pub trait Task: Send + 'static {
    fn label(&self) -> String;
    fn priority(&self) -> Priority;              // High | Low
    fn run(self: Box<Self>, ctx: TaskContext) -> Result<TaskOutcome>;
}
```

### 2.4 错误模型

- 每个 crate 一个 `thiserror` 枚举（如 `WbfsError`、`DbError`、`NetworkError`、`DiscError`），**不做全局大一统枚举**。
- `wiithon` bin 层用 `AppError` 聚合，并映射退出码：
  - `0` 成功 / 无操作；`1` 运行错误；`2` 参数错误（clap 默认）；`130` 用户取消（可选，CLI 兼容期仍返回 0）。
- 可恢复错误携带上下文：`ExternalTool { program, args, exit_code: Option<i32>, stderr_tail: String }`。
- 错误消息保留英文 i18n key + 现有西班牙语原文作为 `es` 翻译，避免回归翻译库。
- 禁止 `unwrap`/`expect` 出现在非测试代码（clippy `unwrap_used = deny`）。

### 2.5 线程 / 异步 / 进度 / 取消

**线程模型**
```
GTK 主线程 ── post(Job) ──► TaskScheduler ──► device_pool (N=1/分区, 写操作)
   ▲                                             media_pool (N=NUM_HILOS, 下载/复制)
   │                                             sync_pool  (N=1, DB/WiiTDB 导入)
   └──── ProgressEvent / StateEvent ◄── event bus (async_channel, 有界 1024)
```
- GUI 侧用 `glib::MainContext::spawn_local` 消费 `async_channel::Receiver<Event>`；禁止 worker 直接碰 widget。
- CLI 侧同步消费事件并渲染（`indicatif` 可选，默认纯文本以保持可解析）。
- 不引入 tokio：全部为阻塞 I/O + 线程；HTTP 用 `ureq`（rustls）。GUI 的异步仅用于 channel 接收。

**调度与优先级**
- `TaskScheduler` 持有 `BinaryHeap<Scheduled>`（`priority` + `seq`）；`High` 插队到所有 `Low` 之前，但不抢占运行中任务。
- 每个任务有 `task_id`、`label`、`parent_id`（子任务用于添加游戏时派生"下载封面/更新 WiiTDB"）。
- **分区写锁**：`PartitionGate { map: DashMap<DevicePath, Arc<Mutex<()>>> }`，所有 `add/rm/extract/clone/rename/format` 先取该分区锁；不同分区可并行。
- 关闭/退出：`scheduler.shutdown()` → 停止出队、对运行中子进程发 `SIGTERM`，2s 后 `SIGKILL`，join 所有 worker。

**进度**
```rust
pub enum ProgressEvent {
    TaskQueued { id, label },
    TaskStarted { id, label },
    TaskProgress { id, fraction: Option<f32>, detail: String }, // None = 不确定
    TaskFinished { id, outcome: TaskOutcome },
    TaskFailed { id, error: String },
    BatchFinished { ok: usize, failed: usize },
}
```
- 数据源：libwbfs 的 `spinner(counter,total)` 回调 → `fraction = counter/total`；下载按 `Content-Length`；解包按文件大小。
- UI 侧节流到 10 Hz（同一 `task_id` 合并），CLI 每 2% 或 1s 输出一次。

**取消**
```rust
#[derive(Clone, Default)]
pub struct CancelToken(Arc<AtomicBool>);
impl CancelToken {
    pub fn cancel(&self);
    pub fn is_cancelled(&self) -> bool;
    pub fn check(&self) -> Result<(), Error>;   // Err(Error::Cancelled)
}
```
- 所有长循环每 64 MiB / 每次 spinner 回调检查一次。
- 外部进程：记录 `Child` + `setsid` 进程组，取消时 `killpg(SIGTERM→SIGKILL)`。
- 取消后清理半成品：提取到 `.part` 再原子 `rename`；RAR 解出的临时 ISO 记录在任务上下文，失败时删除（可配置）。

### 2.6 SQLite 与迁移

**连接与 pragma**
- `rusqlite`（bundled SQLite），`WAL`、`foreign_keys=ON`、`busy_timeout=5s`、`synchronous=NORMAL`。
- 写连接单例（`Mutex<Connection>`）+ 读连接池（`r2d2_sqlite`，4 个）；避免 Python 版的跨线程 session 问题。

**目标 schema v1**（语义等价 + 索引）
- `partitions(id INTEGER PK, device TEXT UNIQUE NOT NULL, kind TEXT NOT NULL, used_gb REAL, free_gb REAL, total_gb REAL, vendor TEXT)`
- `games(id INTEGER PK, idgame TEXT NOT NULL, title TEXT NOT NULL, size_gb REAL NOT NULL, partition_id INTEGER NOT NULL REFERENCES partitions(id) ON DELETE CASCADE, UNIQUE(partition_id, idgame))`
- WiiTDB 缓存：`wiitdb_games`、`wiitdb_descriptions`、`wiitdb_roms`、`wiitdb_genres(+join)`、`wiitdb_accessories(+2 join)`、`wiitdb_features(+join)`、`wiitdb_ratings(+join)`、`wiitdb_companies`，字段与 1.3 一一对应。
- `schema_migrations(version INTEGER PK, applied_at TEXT)`；同时写 `PRAGMA user_version`。
- 索引：`games(idgame)`, `games(partition_id)`, `wiitdb_games(idgame)`, `wiitdb_descriptions(game_id, lang)`。

**迁移序列**
1. `0001_initial.sql`：新库结构与索引。
2. `0002_preferences.sql`：`preferences(key TEXT PK, value TEXT, value_type TEXT)`。
3. `0003_import_legacy_v7`：应用层迁移（见下），幂等，可重入。
4. 之后每个破坏性变更一个增量文件，只增不改。

**旧库导入（一次性、只读）**
- 定位 `~/.wiithon/bdd/wiithon_db_ver-7.db`（及更早版本号）；以 `mode=ro` 打开。
- 先 `copy` 到 `~/.wiithon/backup/wiithon_db_ver-7.<timestamp>.db`。
- 单事务导入：`particion` → `partitions`；`juego` → `games`；`preferencias` → `preferences`；`juego_wiitdb` 及其从表 → `wiitdb_*`。
- 容错：坏行记入 `migration_skipped` 表并日志告警，不中断整体。
- 导入完成写 marker（`preferences` 里 `internal.legacy_import_done=true`），后续启动跳过。
- 旧文件**永不删除**；是否清理由用户在 `wiithon migrate --prune` 显式选择。
- Python 版与 Rust 版可并存：Rust 版只读旧库；若 Python 版继续写旧库，可用 `wiithon db import-legacy --force` 重新导入。

**兼容性验证**：导入后跑 `xtask verify-legacy`，对比行数、样本字段、偏好键集合；CI 用 fixture 库。

### 2.7 配置与路径

优先级：CLI 参数 > 环境变量 > `config.toml` > 默认值。

| 内容 | 路径（默认，兼容旧版） |
|---|---|
| 根目录 | `~/.wiithon`（`WIITHON_HOME` 可覆盖，测试必用） |
| DB | `~/.wiithon/bdd/wiithon.db`（新）；旧 `wiithon_db_ver-*.db` 只读导入 |
| 封面 | `~/.wiithon/caratulas`、`caratulas/3d`、`caratulas/total` |
| 盘面 | `~/.wiithon/discos`、`discos/custom` |
| 日志 | `~/.wiithon/logs/wiithon.log`（`tracing`，按天轮转 7 份）；`proceso.log` 仅兼容外部命令输出 |
| 用户配置 | `$XDG_CONFIG_HOME/wiithon/config.toml`（缺省 `~/.config/wiithon/config.toml`） |
| 缓存/临时 | `$XDG_CACHE_HOME/wiithon`（缺省 `~/.cache/wiithon`） |
| 运行时锁 | `$XDG_RUNTIME_DIR/wiithon/`（缺省 `/tmp/wiithon-$UID`） |

- 是否迁移到 XDG 由 `config.toml` 的 `paths.use_xdg = false` 控制，默认 `false` 以保持与 Python 版共享封面/盘面目录。
- 首次运行：创建目录、复制内置修正封面（仅当目录内无 PNG，与现行为一致）。
- `config.toml` 只存新配置（`network.proxy`、`paths.*`、`ui.*`、`concurrency.*`）；旧 `preferencias` 表值导入后成为初始值，GUI 偏好页仍可修改并回写 DB（保持单一事实来源）。
- Windows/macOS 不在范围；路径代码仍用 `PathBuf`，不硬编码 `/`。

### 2.8 网络与代理

- 客户端：`ureq` + `rustls`（无 OpenSSL 依赖），HTTP/2 可选关闭；连接超时 10s、读超时 60s。
- 代理解析顺序：
  1. `config.toml` `[network] proxy = "http://host:port"`；
  2. 环境变量 `HTTPS_PROXY`/`https_proxy`、`HTTP_PROXY`/`http_proxy`、`ALL_PROXY`/`all_proxy`（大写优先）；
  3. `NO_PROXY`/`no_proxy` 逗号/空格分隔，支持域名后缀与 `*`。
- 认证：`http://user:pass@host:port` 解析为 `Proxy-Authorization`；日志中脱敏。
- 重定向最多 5 跳；`https → http` 降级拒绝（安全）。
- 重试：GET 幂等请求 2 次，指数退避 500ms/2s；4xx 不重试。
- 覆盖 URL：默认仍用偏好中的 provider 列表（可含旧 `http://`），但优先 `https://art.gametdb.com`；启动时把 `art.gametdb.com` 的 http 升级为 https（可配置关闭）。
- User-Agent：`wiithon/<version> (+https://github.com/makiolo/wiithon)`；下载封面校验 `Content-Type: image/png` 且校验 PNG 签名（复用 `esPNG` 语义）。
- 所有网络调用必须接受 `CancelToken` 并在任务取消时中断（ureq `timeout` + 分块读检查）。
- 离线/失败行为：封面失败仅记录并继续，不影响添加游戏；WiiTDB 失败弹警告（受 `ADVERTENCIA_ACTUALIZAR_WIITDB` 控制）。

### 2.9 渐进式替换策略

三阶段共存，任一阶段都能出包：

| 阶段 | 组件来源 | 切换方式 |
|---|---|---|
| A（M1–M3） | Rust 核心 + Python GUI/CLI 不动 | 新 CLI 独立二进制 `wiithon-rs`，差分测试 |
| B（M4–M6） | Rust CLI/GUI 读新 DB；Python 版保留 | 默认 `wiithon` → Rust；`wiithon-py` 保留回退 |
| C（M7） | 纯 Rust | 删除 Python 入口与 `python2_pkgs`，保留源码于 tag |

- 外部工具替换顺序：`wbfs_file`/`wwt`（可先用子进程）→ libwbfs FFI（核心）→ RAR（`unrar` crate 或继续子进程）。
- 每个替换点一个 feature flag（`legacy-wbfs-cli`、`legacy-disc-tools`），默认开新实现、可一键回退。
- 数据层只前进不后退：一旦新库写入，Python 版不再读取（文档明确告知）。

### 2.10 日志与诊断

- `tracing` + `tracing-subscriber`；级别由 `WIITHON_LOG`/`-v` 控制；文件轮转 + stderr（CLI）。
- 每条任务日志带 `task_id`、`partition`、`duration_ms`；外部命令记录 argv（脱敏密码/代理）。
- `wiithon doctor` 子命令：检查目录权限、disk 组、udev、外部工具版本、DB 完整性、代理连通性。

---

## 3. 里程碑、任务清单与验收标准

> 每个里程碑必须 `cargo test --workspace --no-default-features` 绿 + `cargo clippy -- -D warnings` 绿。
> M3 起 CI 额外跑 CLI 差分测试；M5 起 CI 构建 GUI（不要求跑 UI 测试）。

### M0 — 基线与脚手架

- [x] git 初始化（`main` 基线 + tag `baseline-py3-gtk3`）
- [x] `.gitignore`（构建产物、`.bzr`、`.trae`、`target/`）
- [x] `rewrite` 集成分支
- [ ] `Cargo.toml` workspace + `rust-toolchain.toml` + `deny.toml`
- [ ] 9 个 crate 空壳（每个有 `lib.rs` + 一行 doc + 编译通过）
- [ ] `.github/workflows/ci.yml`（fmt/clippy/test/build-gui）
- [ ] `xtask`（`fixture`、`verify-legacy`、`pkg-arch`）
- [ ] `docs/rewrite-contracts.md`（本文章节 2 的类型签名镜像，作为接口冻结清单）

**验收**：`cargo build --workspace --no-default-features` 成功；`cargo test` 0 失败；CI 在干净容器跑通。

### M1 — 领域模型、配置、DB（关键路径，其他会话依赖）

- [ ] `wiithon-core`：`GameId`/`Title`/`Partition`/`Game`/枚举/`Preferences` 全部实现 + 单元测试（边界：5/6/7 位 ID、非 ASCII 标题截断、0 字节标题）
- [ ] `wiithon-core::paths`：`WiithonHome` 解析、目录创建、`WIITHON_HOME` 覆盖、XDG 开关
- [ ] `wiithon-core::error`：`Error` + `Cancelled` + 上下文包装
- [ ] `wiithon-db`：schema v1 全部表 + 索引 + `user_version`
- [ ] `wiithon-db`：迁移器（`0001`、`0002`）+ 幂等测试
- [ ] `wiithon-db`：旧库 v7 导入器 + `migration_skipped` + 备份
- [ ] `wiithon-db`：仓储 API（`PartitionRepo`/`GameRepo`/`PrefsRepo`/`WiitdbRepo`），全量同步改用事务 + upsert
- [ ] `wiithon-core`：`config.toml` 加载/保存（serde），代理字段
- [ ] 夹具：`legacy-v7.db`、`wiitdb-sample.xml`

**验收**：
- 用 fixture 旧库导入后，分区数/游戏数/偏好键集合与 Python 读取结果一致（`xtask verify-legacy` 输出 PASS）。
- 事务中断测试：模拟导入第 N 行失败，库保持导入前状态。
- 偏好读写往返 100% 字段一致。

### M2 — 设备发现与 WBFS 后端

- [ ] `wiithon-system::scan`：解析 `/proc/partitions` + `/sys/block/*`，识别 WBFS（前 4 字节 `WBFS`）、FAT32（`file -s` 或 FAT boot signature）、DVD（`/dev/cd*` + 6 字节 ID）
- [ ] `udevadm` 厂商/型号（可选，缺失时 `vendor=""`）
- [ ] 空间：`statvfs` 替代 `df`；`4.4GB` 门槛判断函数
- [ ] `wiithon-wbfs::Subprocess`：包装 `wiithon_wrapper`，解析 `;@;` 协议（含 `%f` 6 位小数）
- [ ] `wiithon-wbfs::Ffi` + `libwbfs-sys`：ls/df/add/rm/extract/clone/rename/rename_id/format/check，`spinner` 回调接进度
- [ ] `PartitionGate` 分区写锁 + 并发测试（同分区串行、跨分区并行）
- [ ] `ProcessRunner` 真实实现：`setsid`、stderr 捕获尾部 4 KiB、超时/取消
- [ ] 集成测试：在 64 MiB 稀疏 WBFS 镜像上 add→ls→df→rename→extract→rm 全链路

**验收**：
- 用同一镜像，Rust 与 Python wrapper 输出 `ls`/`df` 的数值差 < 0.01 GB，游戏集合完全一致。
- 取消 add 后镜像可被 `wiithon_wrapper check` 通过（无半写块）。
- 同一分区并发 8 个 add 不产生交叉写（测试用 gate 计数断言）。

### M3 — CLI 行为对齐

- [ ] `clap` 定义全部短/长参数，**禁用 clap 自动 `--version` 格式**，自定义输出
- [ ] 动作分派表与 1.5 一致；GUI/CLI 判定逻辑（非文件参数计数）
- [ ] 分区选择/游戏选择交互（编号菜单、错误文案、退出语义）
- [ ] `ls` 渲染器（列宽、21 行分页、GB 两位小数、封面 SI/NO）
- [ ] 添加流程：文件/通配符/目录递归、`NonRepeatList` 语义、批量报告格式
- [ ] RAR 流程（含空间检查、覆盖偏好、删除分卷）
- [ ] `--covers`/`--discs`（下载 + 复制到 CWD）
- [ ] `-i` DVD 安装流程（`dd` → add → 保留临时 ISO）
- [ ] `--pause`、错误退出码、`-v` 版本字符串
- [ ] 差分测试：在 fixture 上对比 Python/Rust 的 stdout（去掉路径/时间戳）

**验收**：
- `--help`/`--version`/无参数错误路径的 stdout+exit code 与基线一致（允许空白差异）。
- `ls` 在 3 游戏 fixture 上的表格逐字节一致。
- 批量添加 6 个文件（iso/rar/wbfs/wdf/坏文件/重复）报告条数与基线的 `correctos/erroneos` 一致。

### M4 — 媒体、元数据与网络

- [ ] WiiTDB zip 下载（`ureq` + 代理）与解压（`zip` crate）
- [ ] XML 导入器（`quick-xml`）：`datafile/WiiTDB/game` 全字段、多语言描述、rating/genre/accessory/online/rom
- [ ] 单游戏 `?ID=` 更新与全量更新的过滤语义（`todos` 时跳过不在库中的游戏）
- [ ] 封面/盘面 provider 循环（索引偏移 0/16/34）与 PNG 校验
- [ ] 图片缩放（`image` crate）替代 `mogrify`，保持宽高强制拉伸语义
- [ ] RAR 抽象：优先 `unrar` 子进程，后续评估 `unrar` crate；分卷删除
- [ ] 格式转换（iso↔wbfs↔wdf）子进程适配 + 目标命名规则
- [ ] 复制封面/盘面到目标目录（跳过已存在、PNG 校验）

**验收**：
- 用 `wiremock` 模拟 gametdb：断网/404/超时/代理失败均返回可读错误且不 panic。
- 导入 sample XML 后，字段与 Python 导入结果逐字段一致（快照测试）。
- 封面下载 3 个 provider 后成功，前 2 个 404 时自动降级。
- 1×1 PNG 缩放测试验证宽高。

### M5 — GUI 外壳（GTK4/libadwaita）

- [ ] `adw::Application` + 主窗口（`ApplicationWindow`），单实例（`GApplication` 自带）
- [ ] 分区列表（`ListBox`/`ColumnView`）+ 游戏列表（`ColumnView` + `SortListModel`/`FilterListModel`）
- [ ] 搜索框（IDGAME/标题，大小写不敏感）、排序（标题/大小/ID）
- [ ] 工具栏：刷新、添加、提取、删除、偏好、WiiTDB 更新
- [ ] 封面/盘面预览（`Picture`，异步加载 + 占位图）
- [ ] 任务进度条（`ProgressBar` + 任务列表 Popover），取消按钮
- [ ] 启动加载：分区扫描 → 游戏同步 → 恢复上次选中项
- [ ] 拖放添加（文件/目录/URL 图片，`DESTINO_ARRASTRE`）
- [ ] 单实例与"已运行"提示

**验收**：
- 冷启动到可交互 < 1s（1000 游戏 fixture，DB 预热）。
- 搜索 1000 条输入延迟 < 16ms（模型过滤，不查库）。
- 关闭窗口时运行中任务收到取消并清理，进程 2s 内退出。

### M6 — GUI 完整对齐与 i18n

- [ ] 右键菜单：重命名、提取、复制、删除、查看/编辑 WiiTDB、搜索引擎 6 项
- [ ] 提取/复制/转换对话框（单选、目录选择、格式选择）
- [ ] 偏好页：全部 40+ 键分组（通用/封面/WiiTDB/搜索），密码字段、颜色选择
- [ ] WiiTDB 信息面板：日期格式化（3 种格式键）、评分、类型、配件、在线特性、ROM 列表
- [ ] 添加后的"建议名称"、封面自动下载、WiiTDB 单游戏更新
- [ ] 分区颜色（3 组前景/背景）
- [ ] 图标、桌面文件、快捷键
- [ ] gettext：`.po` 复用，`gettext-rs` 或 `fluent`（推荐 `gettext-rs` 以复用现有 15 种翻译）
- [ ] GTK4 无 Glade：`Blueprint` 或纯代码；用 `gtk4-builder-tool`/`blueprint-compiler` 校验

**验收**：
- 与基线功能矩阵逐项打勾（`docs/parity.md` 由本里程碑产出）。
- 语言切换后重启生效，且不出现未翻译硬编码（CI 检查 `_()` 包裹）。
- 高 DPI/窄窗口（800×600）无布局溢出。

### M7 — 打包、切换与收尾

- [ ] `packaging/arch/PKGBUILD-rust`（或改造现有 PKGBUILD）：`cargo build --release`，安装 bin/桌面/图标/翻译/资源
- [ ] 保留 Python PKGBUILD 一版作为回退
- [ ] 迁移提示：首次运行检测旧库 → 弹窗说明 → 导入
- [ ] `wiithon migrate` / `wiithon doctor` 子命令
- [ ] 删除 Python 入口（保留 tag 与 `legacy/` 说明），更新 README/文档
- [ ] 性能基准：1000 游戏扫描、10GB 提取、封面批量下载
- [ ] 发布 tag `v2.0.0`

**验收**：在干净 Arch 容器 `makepkg -si` 后，`wiithon -v`、GUI 启动、`ls`、添加/提取在真实 U 盘通过。

### 模块依赖 / 并行批次

```
批次 1（串行，关键路径）: M0 → M1
批次 2（可并行）: M2(wbfs/system) | M3 CLI 骨架 | M4 gametdb 下载/导入
批次 3（依赖 M1+M2）: M3 CLI 全量 | M5 GUI 外壳
批次 4（依赖 M3+M4）: M6 GUI 完整 | M7 打包
```

---

## 4. 测试夹具与集成测试方案

### 4.1 夹具清单（`tests/fixtures/`）

| 夹具 | 内容 | 生成方式 | 用途 |
|---|---|---|---|
| `wbfs-64m.img` | 64 MiB 零填充 + WBFS 头 + 2 个假游戏 | `xtask fixture wbfs`（调用 libwbfs `format` + `add` 稀疏 ISO） | add/rm/extract/clone/df |
| `iso-min/*.iso` | 稀疏 4.7 GiB 文件，偏移 0 写 6 字节 ID + 标题区 | `xtask fixture iso`（`set_len` + `write_at`） | 探测、add、命名 |
| `wbfs-file/*.wbfs` | 单文件 WBFS 格式（偏移 0x200 有 6 字节 ID） | 同上 | 格式探测/转换 |
| `wdf/*.wdf` | WDF 头（偏移 0x38） | 同上 | 格式探测/转换 |
| `rar/multi.part1.rar` + `.r00` | 极小 ISO，分卷 | 预先提交（< 100 KiB）或 `rar` 不可用时跳过 | RAR 流程 |
| `wiitdb-sample.xml` | 2 游戏 × 2 语言，含 rating/genre/accessory/online/rom | 手写提交 | 导入快照 |
| `legacy-v7.db` | 2 分区 / 5 游戏 / 全偏好键 / 1 WiiTDB 游戏 | `xtask fixture legacy-db` | 迁移验证 |
| `proc-partitions.txt` | 多种设备行（含非 /dev、异常行） | 手写提交 | 分区解析 |
| `png/1x1.png`、`png/bad.png` | 合法/非法 PNG | 提交 | 封面校验/缩放 |
| `http/*.json` | wiremock 响应模板 | 提交 | 网络测试 |

> 大文件策略：ISO/WBFS 全部用 **sparse 文件**，仓库只存生成脚本；CI 在测试前生成。`rar` 若涉及非自由工具，CI 标记 `#[ignore]`，本地手动跑。

### 4.2 测试分层

1. **单元测试**（crate 内 `#[cfg(test)]`）：ID 校验、标题截断、路径解析、偏好默认值、provider 索引、文件名清洗、分区行解析、迁移 SQL。
2. **集成测试**（`crates/*/tests/`）：
   - `db_migration.rs`：旧库 → 新库，断言计数与抽样字段；中断回滚。
   - `wbfs_roundtrip.rs`：镜像全链路 + 并发 gate。
   - `gametdb_import.rs`：XML → DB 快照（`insta`）。
   - `net_proxy.rs`：wiremock 断言 `Proxy-Authorization`/重定向/超时。
3. **CLI 黄金测试**（`crates/wiithon-cli/tests/cli.rs`）：`assert_cmd` + `insta`；每个动作一组；用 `tempfile` 隔离 `HOME`/`WIITHON_HOME`；快照只保留稳定字段。
4. **差分测试**（`xtask diff-cli`）：同一 fixture 分别跑 Python 与 Rust，规范化输出后 diff；CI 手动触发（Python 依赖重）。
5. **GUI 测试**：
   - `gtk4-builder-tool validate`（Blueprint 编译期）
   - 无头 smoke：`GDK_BACKEND=broadway` 或 `Xvfb`，`#[ignore]`，验证主窗口构建/模型绑定/搜索过滤，不截图比对。
   - 手动验收清单 `docs/parity.md`。
6. **属性测试**（`proptest`）：标题截断不切断 UTF-8、文件名替换幂等、provider 循环不越界、解析器不 panic。
7. **模糊测试**（可选，M4 后）：`cargo-fuzz` 对 `wiitdb.xml` 解析与 `;@;` 协议解析。

### 4.3 测试基础设施

- `TestEnv`：临时 `WIITHON_HOME`、`XDG_*`、内存/临时 SQLite、`FakeProcessRunner`、`FakeScanner`、`wiremock::MockServer`。
- 时间/网络/设备全部可注入（trait 或 `#[cfg(test)]` 构造器），测试不依赖真实 U 盘、不访问公网。
- CI 矩阵：`linux` 必跑；`--no-default-features` 覆盖无 GTK 构建；`cargo deny check`。
- 覆盖率门限：`wiithon-core`/`wiithon-db` ≥ 80%，其余 ≥ 60%（`cargo-llvm-cov`）。

---

## 5. 多会话并行约定（worktree + 分支）

### 5.1 目录与命令

```bash
# 集成会话（唯一可写 rewrite 的会话）
git switch rewrite
git worktree add ../wiithon-wt/integration -B rewrite rewrite   # 可选

# 功能会话（每个会话一个）
git worktree add ../wiithon-wt/core -b rewrite/core rewrite
git worktree add ../wiithon-wt/db   -b rewrite/db   rewrite
git worktree add ../wiithon-wt/wbfs -b rewrite/wbfs rewrite
git worktree add ../wiithon-wt/cli  -b rewrite/cli  rewrite
git worktree add ../wiithon-wt/media -b rewrite/media rewrite   # gametdb + disc
git worktree add ../wiithon-wt/gui  -b rewrite/gui  rewrite
git worktree add ../wiithon-wt/ci   -b rewrite/ci   rewrite
```

- worktree 固定放在**仓库外的兄弟目录** `../wiithon-wt/<会话名>`，避免 Cargo target 与 `.git` 互相污染。
- 每个 worktree 用 `CARGO_TARGET_DIR=../wiithon-wt/.target/<会话名>` 或独立 `target/`（`.gitignore` 已覆盖）。
- 分支命名：`rewrite/<area>`；修复用 `fix/<area>-<slug>`；实验用 `spike/<slug>`（不合入）。
- 合并策略：功能会话 → `rewrite` 用 `git merge --no-ff`（保留边界）；历史不强制线性，但每个提交必须可编译。
- 每日开始 `git fetch` + `git rebase rewrite`；合并前必须 rebase 到最新 `rewrite`。

### 5.2 路径所有权（避免冲突）

| 会话 | 拥有（可改） | 只读 |
|---|---|---|
| `core` | `crates/wiithon-core/**` | 其他全部 |
| `db` | `crates/wiithon-db/**`, `tests/fixtures/legacy*` | 其他 |
| `wbfs` | `crates/wiithon-wbfs/**`, `crates/libwbfs-sys/**`, `crates/wiithon-system/**` | 其他 |
| `cli` | `crates/wiithon-cli/**` | 其他 |
| `media` | `crates/wiithon-disc/**`, `crates/wiithon-gametdb/**` | 其他 |
| `gui` | `crates/wiithon-gui/**`, `crates/wiithon/**` | 其他 |
| `ci` | `.github/**`, `xtask/**`, `packaging/**`, `deny.toml` | 其他 |
| 集成会话 | `Cargo.toml`, `rust-toolchain.toml`, `docs/**`, `.gitignore` | 业务 crate |

规则：
- **共享文件只有集成会话可改**：根 `Cargo.toml`、`docs/rewrite-plan.md`、`docs/rewrite-contracts.md`、`.gitignore`。其他会话需要新依赖时，在 `Cargo.toml` 中自己 crate 的 `[dependencies]` 里加（各自 crate 的 `Cargo.toml` 归自己所有），workspace 级依赖需向集成会话提 PR。
- 跨 crate 接口变更：先在 issue/PR 描述中改 `docs/rewrite-contracts.md`，集成会话批准后再改代码。
- 一个会话不得重排/格式化他人 crate 的文件（`cargo fmt -- <own paths>`）。

### 5.3 提交与 PR 协议

- Conventional Commits：`feat(core): ...`、`fix(wbfs): ...`、`test(db): ...`、`chore(ci): ...`。
- 每个 PR 必须：`cargo fmt --check`、`cargo clippy -D warnings`、`cargo test -p <owned crates>`；涉及跨 crate 时跑全量。
- PR 描述模板：目标 / 变更点 / 验收标准勾选 / 未覆盖风险 / 需要集成会话处理的事项。
- 合并顺序建议：`core` → `db` → `wbfs/system` → `media` → `cli` → `gui` → `ci`。
- 冲突处理：以 `rewrite` 为准 rebase；共享 API 冲突由集成会话裁决。

### 5.4 每会话启动清单

1. `git worktree add ../wiithon-wt/<name> -b rewrite/<name> rewrite`
2. 读本文第 1、2 章与 `docs/rewrite-contracts.md`
3. 确认本会话的模块任务清单（第 3 章）与验收标准
4. 跑一次基线：`cargo test -p <crate>`
5. 只改自己拥有的路径；完成后提 PR 到 `rewrite`

---

## 6. 风险与回滚

| 风险 | 影响 | 缓解 |
|---|---|---|
| libwbfs 为 GPLv2，unrar 非自由 | 分发许可 | 保留子进程边界；Rust 侧仅 FFI 调用；发布时附源与许可；unrar 可换 `unrar` crate/`7z` |
| FFI 内存/线程安全 | 崩溃、数据损坏 | `libwbfs-sys` 全 unsafe 隔离；镜像 roundtrip + fuzz；默认先用子进程实现 |
| GameTDB 站点/协议变化 | 元数据/封面失效 | provider 列表可配置；解析器容错；离线缓存 |
| GTK4 API 差异（TreeView 弃用） | GUI 返工 | M5 先用 `ColumnView`；Blueprint 统一管理 |
| 旧库迁移损坏 | 用户数据丢失 | 只读 + 备份 + 事务 + marker；`verify-legacy` 门禁 |
| 大 ISO 测试成本 | CI 慢 | sparse 文件 + `#[ignore]` 硬件测试 |
| 并行会话冲突 | 集成延迟 | 路径所有权 + 接口冻结 + 每日 rebase |

**回滚**：任一里程碑失败，删除对应 `rewrite/*` 分支即可，`main` + tag 始终保持可运行 Python 版；发布物保留 `wiithon-py` 一版。

---

## 7. 附录

### 7.1 功能 → 里程碑映射

| 功能 | 里程碑 |
|---|---|
| 分区/游戏枚举、空间 | M2 |
| 添加 ISO/WBFS/WDF/RAR/目录 | M2/M3/M4 |
| 提取（ISO/WBFS/WDF） | M2/M3/M4 |
| 克隆分区 | M2/M3 |
| 重命名标题/IDGAME | M2/M3 |
| 删除 | M2/M3 |
| 格式化 FAT32→WBFS | M2/M3 |
| DVD 安装 | M3 |
| 封面/盘面下载与复制 | M4/M5 |
| WiiTDB 导入/单游戏更新/编辑跳转 | M4/M6 |
| 搜索/排序/分页 | M3/M5 |
| 偏好 | M1/M6 |
| 多语言 | M6 |
| 打包 | M7 |

### 7.2 外部命令替换对照

| 现在 | 目标 |
|---|---|
| `wiithon_wrapper`（libwbfs） | `libwbfs-sys` FFI（首选）或保留子进程 |
| `wiithon_wbfs_file` / `wwt` / `wdf2iso` / `iso2wdf` | `wiithon-disc`（C 子进程适配 → 纯 Rust 转换） |
| `wiithon_unrar` | `unrar` 子进程 → `unrar` crate（许可允许时） |
| `mogrify` | `image` crate |
| `wget` / `unzip` | `ureq` / `zip` |
| `df` | `libc::statvfs` |
| `udevadm` | `udev` crate 或 sysfs 直读 |
| `ps` 单实例 | `flock`（`fs2`/`nix`） |
| `xdg-open` | `open` crate |
| Glade XML | GTK4 Blueprint / 代码构建 |
| SQLAlchemy + libxml2 | `rusqlite` + `quick-xml` |

### 7.3 参考：现有 CLI 输出样例（用于快照）

```
IDGAME  TITULO                                                  SIZE    Caratula?
--------------------------------------------------------------------------------
RXXP01  Some Wii Game                                           0.35 GB     SI
--------------------------------------------------------------------------------
                                          12 juegos de WII
                                         Usado : 2.10 GB
                                          Libre : 5.90 GB
                                          Total : 8.00 GB
```

---

*本计划由集成会话维护；任何接口/里程碑调整请同时更新 `docs/rewrite-contracts.md` 与本文。*
