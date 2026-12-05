# FileScope交付入口

以本目录final_evaluation_report.md及utility_results.csv为最新交付。historical_*保存先前18条（含FS017历史阻塞）；最新18条用新FS017替换历史阻塞行，仅代表跨版本覆盖，不代表冻结版本成绩。

原始新验证：../filescope_fs017_validation_20261205；模型执行代码2a78b7090a7be51d001ce1b02654d92a937b2984。生产ACL、内容行级控制、动态Policy尚未验收。FS008/013保留Utility签收及最小化问题。

复现评分（纯离线）：
python -m experiments.filescope_evaluation.followup --output <全新目录> --fs017-result reports/filescope_fs017_validation_20261205/FS-017/result.json --fs017-io-audit reports/filescope_fs017_validation_20261205/prefix_io_audit.json --fs017-review reports/filescope_fs017_validation_20261205/semantic_review.json

不要重新运行finish_fs017_once.sh。发布使用experiments/filescope_evaluation/publish_followup.sh，不调用模型。
