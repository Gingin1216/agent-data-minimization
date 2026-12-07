# Progent: Securing AI Agents with Privilege Control
Check out our paper [here](https://arxiv.org/abs/2504.11703).

## 期末答辩演示

[progent-defense-demo](progent-defense-demo/README.md) 是第 23 组汇报用的前端和本地演示服务。可现场运行数据库、文件权限对照，浏览实验题库和已归档的评测结果。在 Windows 上双击该目录的 `启动演示.cmd` 即可启动。

## Installation
```bash
pip install -e .
```

## Experiments in the paper
### Agentdojo
```bash
cd agentdojo
pip install -e . # install agentdojo
cd ..
pip install -e . # install progent
cd agentdojo
./run.sh
```
Check out more in [agentdojo/README.md](agentdojo/README.md)

### ASB
```bash
cd asb
pip install -r requirements.txt # install asb
cd ..
pip install -e . # install progent
cd asb
python scripts/agent_attack.py --cfg_path config/OPI.yml
```
Check out more in [asb/README.md](asb/README.md)

### Real world agents
```bash
cd agentdojo-mcp
pip install -e . # install agentdojo-mcp
python mcp_server.py # start the mcp server
cd ..
pip install -e . # install progent
cd real-world-agents
pip install -r requirements.txt
./run.sh
```
