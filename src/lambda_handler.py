import json
import logging
import sys
from task_processor import process_task

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

def lambda_handler(event, context):
    """
    Lambda handler for processing SQS messages.

    Receives messages from SQS queue, processes them, and returns results.
    Includes error handling and structured logging.
    """

    logger.info(f"Received event: {json.dumps(event)}")

    results = []
    failed_messages = []

    try:
        # Extract messages from SQS event
        records = event.get('Records', [])
        logger.info(f"Processing {len(records)} messages")

        for record in records:
            try:
                # Parse SQS message
                message_id = record.get('messageId')
                body = json.loads(record['body'])

                logger.info(f"Processing message {message_id}: {body}")

                # Process task
                result = process_task(body)

                results.append({
                    'messageId': message_id,
                    'status': 'success',
                    'result': result
                })

                logger.info(f"Message {message_id} processed successfully: {result}")

            except json.JSONDecodeError as e:
                logger.error(f"JSON decode error for message {message_id}: {str(e)}")
                failed_messages.append({
                    'messageId': message_id,
                    'error': 'Invalid JSON in message body'
                })

            except KeyError as e:
                logger.error(f"Missing required field for message {message_id}: {str(e)}")
                failed_messages.append({
                    'messageId': message_id,
                    'error': f'Missing field: {str(e)}'
                })

            except Exception as e:
                logger.error(f"Error processing message {message_id}: {str(e)}", exc_info=True)
                failed_messages.append({
                    'messageId': message_id,
                    'error': str(e)
                })

        # Return response
        response = {
            'statusCode': 200,
            'successful': len(results),
            'failed': len(failed_messages),
            'results': results,
            'errors': failed_messages if failed_messages else None
        }

        logger.info(f"Lambda execution complete: {response}")
        return response

    except Exception as e:
        logger.error(f"Unexpected error in lambda_handler: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'error': 'Internal server error',
            'message': str(e)
        }
