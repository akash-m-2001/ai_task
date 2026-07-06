import logging
import os
import json
import boto3

logger = logging.getLogger()

# Bedrock model for Q&A (Amazon Nova Lite - budget-friendly)
BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "amazon.nova-lite-v1:0")
bedrock_runtime = boto3.client("bedrock-runtime")

def process_task(task):
    """
    Core task processing logic.

    Args:
        task (dict): Task with 'task_type' and task-specific fields

    Returns:
        Result of task processing

    Raises:
        ValueError: If task_type is invalid
        KeyError: If required fields are missing
    """

    # Validate task_type
    if 'task_type' not in task:
        raise KeyError('task_type')

    task_type = task['task_type']
    logger.info(f"Processing task type: {task_type}")

    # Execute task based on type
    if task_type == "uppercase":
        if 'data' not in task:
            raise KeyError('data')
        return task['data'].upper()

    elif task_type == "length":
        if 'data' not in task:
            raise KeyError('data')
        return len(task['data'])

    elif task_type == "reverse":
        if 'data' not in task:
            raise KeyError('data')
        return task['data'][::-1]

    elif task_type == "count_words":
        if 'data' not in task:
            raise KeyError('data')
        return len(task['data'].split())

    elif task_type == "qa":
        return answer_question(task)

    else:
        raise ValueError(f"Unknown task type: {task_type}")


def answer_question(task):
    """
    Use AWS Bedrock to answer a question based on context.

    Args:
        task (dict): Must contain 'question' and 'context' fields

    Returns:
        Answer string

    Raises:
        KeyError: If required fields are missing
        ValueError: If Bedrock API call fails
    """

    if "question" not in task:
        raise KeyError("question")
    if "context" not in task:
        raise KeyError("context")

    question = task["question"]
    context = task["context"]

    logger.info(f"Q&A: question='{question}' context='{context[:50]}...' model={BEDROCK_MODEL_ID}")

    try:
        # Prepare prompt for Bedrock (Nova uses messages format)
        user_message = f"""Answer the following question based on the provided context.

Context: {context}

Question: {question}"""

        # Invoke Bedrock model with messages format
        response = bedrock_runtime.invoke_model(
            modelId=BEDROCK_MODEL_ID,
            body=json.dumps({
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "text": user_message
                            }
                        ]
                    }
                ]
            })
        )

        # Parse response
        result = json.loads(response["body"].read())

        # Extract answer (Nova returns in output.message.content blocks)
        answer = "No answer found"
        if "output" in result and "message" in result["output"]:
            content = result["output"]["message"].get("content", [])
            if isinstance(content, list) and len(content) > 0:
                answer = content[0].get("text", "No answer found").strip()
        elif "content" in result and isinstance(result["content"], list) and len(result["content"]) > 0:
            answer = result["content"][0].get("text", "No answer found").strip()

        logger.info(f"Q&A answer: {answer}")
        return answer

    except Exception as e:
        logger.error(f"Bedrock API error: {str(e)}")
        raise ValueError(f"Failed to call Bedrock API: {str(e)}")
