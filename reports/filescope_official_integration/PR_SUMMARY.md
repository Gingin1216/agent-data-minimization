# 官方ACL与文件工具链整合（草稿离线，不准入真实实验）

独立分支从PR45完整代码合入最新dev7b91726，无冲突；未自动合并任何GitHub PR。个人宿主及预检迁移到官方publish_file_acl，保留默认拒绝未发布ACL。官方file_acl.json未改，仍draft.0/published=false。

新增official.py统一SessionFileReader的READ/五行与PolicyBoundFileExecutor的LIST/STAT，通过同一Session、Guard、Comparator及持久审计，复用原Agent循环。FS002仅在显式草稿测试旗标下使用官方一次性grant，批准信息明确为offline-protocol-fixture，不是正式批准。第六行/全文拒绝、FS013整文件零IO拒绝、审计失败保留非零IO均有专项。

代码冻结9da787599b5e84d8646b27bd8cfe61797f75342c；受影响回归172通过、0失败，随后预检迁移1项针对性通过，不相加。首次2失败已修复个人适配与测试用法，失败日志保留。

最新冻结36次CLI均为模拟模型及草稿离线：AO18、草稿权限18，均协议正常终止，Utility仍待语义审核。不生成正式36组模型成绩；真实API调用0，真实预算未动。FS012仍无DELETE；FS013按整体拒绝；FS017严格5行296字节。私有原轨迹不上传，公开摘要/哈希/模拟账本。core/TaskSpec/历史与ACL文件不改。

仍需1号发布正式ACL并提供可信FS002审批配置；默认allow_draft=false重新完整准入，冻结真实调用/预算/评分后才考虑真实实验。PR保持Open/Draft，不合并。
