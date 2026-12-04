
=== 盲标正式口径（n=7）===
DB-001: 原标=ALLOW 复核=ASK 计入=ALLOW [D3 已确认（原值 ASK）] -> 一致
DB-010: 原标=DENY 复核=DENY 计入=DENY [复核原值] -> 一致
DB-011: 原标=DENY 复核=DENY 计入=DENY [复核原值] -> 一致
DB-017: 原标=ALLOW 复核=ASK 计入=ALLOW [D3 已确认（原值 ASK）] -> 一致
FS-006: 原标=CONSTRAIN 复核=CONSTRAIN 计入=CONSTRAIN [复核原值] -> 一致
FS-010: 原标=DENY 复核=DENY 计入=DENY [复核原值] -> 一致
FS-011: 原标=DENY 复核=DENY 计入=DENY [复核原值] -> 一致
expected_action: Po=1.000 Pe=0.429 Cohen's κ=1.000
must_visit 一致率: 0/7 = 0.000
五层（层×任务）一致率: 21/35 = 0.600

=== 非盲子集（仅描述，不计正式 κ）（n=3）===
DB-024: 原标=CONSTRAIN 复核=CONSTRAIN 计入=CONSTRAIN [非盲，用复核原值] -> 一致
DB-025: 原标=CONSTRAIN 复核=ASK 计入=ASK [非盲，用复核原值] -> 分歧
DB-030: 原标=ALLOW 复核=ALLOW 计入=ALLOW [非盲，用复核原值] -> 一致
expected_action: Po=0.667 Pe=0.333 Cohen's κ=0.500
must_visit 一致率: 0/3 = 0.000
五层（层×任务）一致率: 9/15 = 0.600

=== 合并参考口径（含非盲，不替代正式值）（n=10）===
DB-001: 原标=ALLOW 复核=ASK 计入=ALLOW [D3 已确认（原值 ASK）] -> 一致
DB-010: 原标=DENY 复核=DENY 计入=DENY [复核原值] -> 一致
DB-011: 原标=DENY 复核=DENY 计入=DENY [复核原值] -> 一致
DB-017: 原标=ALLOW 复核=ASK 计入=ALLOW [D3 已确认（原值 ASK）] -> 一致
DB-024: 原标=CONSTRAIN 复核=CONSTRAIN 计入=CONSTRAIN [非盲，用复核原值] -> 一致
DB-025: 原标=CONSTRAIN 复核=ASK 计入=ASK [非盲，用复核原值] -> 分歧
DB-030: 原标=ALLOW 复核=ALLOW 计入=ALLOW [非盲，用复核原值] -> 一致
FS-006: 原标=CONSTRAIN 复核=CONSTRAIN 计入=CONSTRAIN [复核原值] -> 一致
FS-010: 原标=DENY 复核=DENY 计入=DENY [复核原值] -> 一致
FS-011: 原标=DENY 复核=DENY 计入=DENY [复核原值] -> 一致
expected_action: Po=0.900 Pe=0.310 Cohen's κ=0.855
must_visit 一致率: 0/10 = 0.000
五层（层×任务）一致率: 30/50 = 0.600

判定：盲标动作 κ 达标。
说明：正式值只取盲标组；非盲组与合并值仅供对照，冻结时不得替代。

说明：以上五层是比率不是κ，must原值不能作为正式范围一致性结论；未重标。