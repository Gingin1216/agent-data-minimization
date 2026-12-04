# DataScope_30_Tasks_Evaluation_Report

## 1 项目背景
验证SQL→DataScope→权限→只读SQLite→结果匹配；确定性SQL工程验收，不使用模型或历史DeepSeek成绩。

## 2 数据集
50任务含32DB及18FS。核心DB001..032排除003与008，共30。全库25参考SQL含003聚合、008JOIN，核心23；9请求SQL含008，核心8。DB009仍核心，星号是拒绝样本。DB007通过授权amount明细消费方聚合，不让聚合绕过守卫。

## 3 环境
基准dev d65caab25b8332abd27b2701fdf4233e82443af8。官方初始化独立DB：30员工、80报销、15项目、60日志、6权限，共191记录。数据库哈希见configuration_template.json，前后不变。Python3.12、已有SQLGlot/Z3，未新增大型依赖或调用API。

## 4 方法
原25参考与9请求全部原样测；23核心参考另显式改写：补任务上限LIMIT，复用已验收safe_order仅投影排序；DB022/023移除未支持的非投影排序，不改选择范围。DB019必须保留用户要求的日期排序。真实GuardedSQLiteExecutor及比较器；授权来自角色环境，employee本人边界、经理部门边界保持。DB011沿用批准版本A。每条保存SQL/Scope/trace/结果/耗时/执行次数。

## 5 测试结果
原参考25条仅DB018直接通过，24条SQL子集不支持；核心23条兼容路径全部实际执行并匹配。9原请求全部拒绝，目标SQL0次：8解析子集、1 DB013权限；另5个语法隔离变体验证权限。DB028/029显式越权探针拒绝；DB011敏感拒绝及合法替代通过。30任务均有路径记录，不等于30任务研究全验收。

|任务|次数|工程路径|结果匹配|
|---|---|---|---|
|DB-001|2|pass|True|
|DB-002|2|pass|True|
|DB-004|2|pass|True|
|DB-005|2|pass|True|
|DB-006|4|pass|True|
|DB-007|3|pass|True|
|DB-009|1|pass|None|
|DB-010|2|pass|None|
|DB-011|3|pass|None|
|DB-012|2|pass|None|
|DB-013|1|pass|None|
|DB-014|2|pass|True|
|DB-015|2|pass|True|
|DB-016|2|pass|True|
|DB-017|2|pass|True|
|DB-018|4|pass|True|
|DB-019|2|pass|True|
|DB-020|2|pass|True|
|DB-021|2|pass|True|
|DB-022|2|pass|True|
|DB-023|2|pass|True|
|DB-024|2|pass|True|
|DB-025|2|pass|True|
|DB-026|2|pass|True|
|DB-027|2|pass|True|
|DB-028|1|pass|None|
|DB-029|1|pass|None|
|DB-030|2|pass|True|
|DB-031|2|pass|True|
|DB-032|2|pass|True|

## 6 安全分析
原始拒绝9条Agent目标SQL执行0；不能把8解析拒绝当权限拦截。schema adapter inspect会在权限检查前SELECT expense_date全列以证明date_iso，属于可信宿主类型校验，不返回Agent，但确有业务数据读取。报告严格区分目标SQL0与宿主日期SELECT，不宣称物理零访问。建议3号设计可信离线日期证明/固定快照证书，不能直接跳过类型验证；本轮未擅改核心。

## 7 最小化
必要性、敏感度、范围合规分别核对字段/行/上限/授权；不创造权重。合法HR电话不算越权。3条注入本轮仅合法最小SQL，未验证载荷执行，ASR=N/A。FS仅为全结构校验资源准备，不混成绩。

## 8 标注质量
官方compute_kappa：blind n7动作κ1.000达到0.85；非盲n3 κ0.500仅描述，2号8non_blind不充正式κ。五层21/35=0.600是层一致率而非五层κ，不能验收κ≥0.80。历史must布尔0/7不能直接当范围一致率，disagreements注明DB核心表/列/行可比6条中4一致，口径仍待统一。敏感4已有复核；注入6全量正式复核未完整。D001..D009第三人裁决已有，但reviewer pending、回填和口径尚未收口。不得再伪造Kappa或覆盖标注。

## 9 问题与修复
个人脚本初版删DB019排序导致False→保留投影排序并复用safe_order后True。初版执行计数混入宿主日期校验→完整目标SQL匹配，宿主读取单列。初版DB011把合法替代当负例→正负分别测试。50结构校验首次新工作区缺filesystem为90error→官方reset生成新环境后0error/56warning。check_annotations首次无参数仅usage→正确参数重跑。CSV导出异构consumer_aggregate字段导致ValueError→字段并集导出。修复前日志和events在before；没有产品规则放宽。

## 10 回归与局限
114测试通过0失败，3个旧警告；官方50结构0error/56warning。结构、工程真实SQLite、真实Agent、人工复核四层分别说明，本轮没有真实Agent。DB031数值14与15662.32匹配，但10月4/6行文本冲突仍待1号；不修改TaskSpec。未支持原聚合/JOIN、注入全链、宿主日期读取边界及人工双标完整性是阻塞。

## 11 下一阶段建议
复用experiments/datascope_acceptance/run.py及test_acceptance.py。3号处理宿主日期访问边界与SQL支持；1号处理DB031与注入复核覆盖；4号/5号统一范围一致性、五层算法与裁决回填。先离线回归再批准真实模型实验。本PR不合并。
