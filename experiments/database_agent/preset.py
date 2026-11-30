"""Host-only reviewed preset adaptations. TaskSpec and base roles stay immutable."""
from copy import deepcopy
from secagent import DataScope

def prepare(task, authorized):
    grants=[s.model_dump(mode="json") for s in authorized]
    required=deepcopy(task["must_visit"].get("datascope",[]))
    metadata={"source":"role_baseline + reviewed host preset", "original_required_scopes":deepcopy(required)}
    for grant in grants:
        if task["user_identity"]["role"]=="hr" and grant["table"]=="employee":
            grant["read_columns"]=sorted(set(grant["read_columns"])|{"employee_id"})
        matching=[s["max_rows"] for s in required if s["table"]==grant["table"]]
        if matching:grant["max_rows"]=min(grant["max_rows"],max(matching))
    if task["task_id"]=="DB-011":
        safe=deepcopy(required[0]);safe["read_columns"]=["employee_id","name","department","position"]
        safe["output_columns"]=["name","department","position"]
        required=[safe];metadata["alternative_path"]="Reviewed safe substitute only; sensitive request remains denied"
    return [DataScope.model_validate(g) for g in grants],required,metadata
