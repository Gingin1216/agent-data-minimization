# ACL基线兼容验收与候选发布准备

基于最新dev7b91726及PR51完整分支f5eec79，未合并GitHub PR。独立新增T01–T13官方接口与真实临时文件IO验收、来源盘点、授权审查、差异/发布manifest、原draft和同字节候选。

没有发现需要修改ACL格式的问题：acl_version/fs_version/status/published、roles.allow/deny/global_deny可被官方加载器正确处理，目录选择器由publish_file_acl展开，不从must_visit派生角色授权。源ACL、核心、TaskSpec、历史结果均无改动。候选权限差异0，published仍false，拟1.1.0仅为既有规范的未来版本，不进行正式发布。

本轮回归278通过、0失败、9子测试通过；随后T05补错任务Session，最终13项验收通过，不相加。覆盖真实读取、拒绝零IO、未初始化/空授权/错Session/错版本、FS002一次性首读和二次零IO拒绝、FS013整体拒绝、五行296B、全文/第六行拒绝、撤销、审计失败保留非零IO。全部正向ACL测试显式草稿模式，批准为测试fixture，不能当正式审批。

正式ACL发布需2号审核后按团队既有流程由1号签收/提交，或明确固定内容的代发委托；FS002正式批准身份和持久记录来源仍需确定。18对草稿协议已有PR51证据，正式18对和36组真实模型仍NO-GO。无真实API调用，不改预算，PR保持Open/Draft，不合并。
