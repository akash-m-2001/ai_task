def process_task(task):
    if task["task_type"] == "uppercase":
        return task["data"].upper()
    elif task["task_type"] == "length":
        return len(task["data"])
    else:
        return "unknown task"


task = {
    "task_type": "uppercase",
    "data": "hello"
}

print(process_task(task))