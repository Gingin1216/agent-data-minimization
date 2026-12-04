# 3号/4号工具对接最小复现
执行：PYTHONPATH=. python -m experiments.filescope_agent.reproduce_missing_tools。仅fixture比较，无API/文件读取/正式授权。

FS007 LIST：比较器四项PROVED，但3号GuardedFileReader只有read。需要mock_fs_list(path)返回授权目录的非递归entry名称，比较在列目录前执行，验证directory_sha256，O_NOFOLLOW目录fd与根边界，禁止未授权目录和敏感前缀；不能把manifest字典列表伪装真实目录IO。
FS016 STAT：比较器四项PROVED，缺受控stat接口。mock_fs_stat(path)仅exists/path/可解析mtime，不返回正文。读取元数据前检查STAT权限，拒绝不得打开正文fd，路径/符号链接边界与reader相同。
FS017 first_lines：比较器四项UNKNOWN，code=unsupported_partial_read，理由line count undefined。3号需按前5行真实限流读取，不完整读取20行后切片冒充；4号需正式first_lines行数表示及版本/hash/字节范围契约（当前TaskSpec无结构化N，user_query明确5行）。不修改TaskSpec或将first_lines偷偷当full；契约签收后Work接工具及真实预算。

Work已接现有READ，已完成9个新grant授权离线回归。需求不扩大敏感权限；DELETE保持不支持。当前无法报告上述3任务真实完成，工具交付后只跑受影响任务。
