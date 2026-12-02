"""ToolCallingAgent bridge for the existing ModelProxy and private executor APIs."""
import json
from track_a.contracts import json_utf8

from smolagents import Model, ToolCallingAgent, tool
from smolagents.models import ChatMessage

from track_a.contracts import model_response
from track_a.run_loop import RunError, initial_messages


class BoundedAgent(ToolCallingAgent):
    def _handle_max_steps_reached(self, task):
        # The SDK normally makes one more model request to synthesize an answer.
        raise RunError('step_limit')


def run_smolagents(history, message, config, generate, execute, emit, check_active):
    # Keep the v2 wire representation stable for this comparison.
    messages = initial_messages(history, message, config)
    usage, observations = [], []
    seen = set()
    failure = None

    @tool
    def workspace(call_json: str) -> str:
        """Execute a validated tool request via the session executor.

        Args:
            call_json: Serialized v2 call with its original tool ID.
        """
        nonlocal failure
        if failure is not None:
            raise failure
        try:
            check_active()
            call = json.loads(call_json)
            result = execute(call)
            observations.append({'id': call['id'], 'result': result})
            return json.dumps(result)
        except Exception as exc:
            # Never allow SDK retries after an uncertain side effect.
            failure = exc
            raise

    class ProxyModel(Model):
        def generate(self, sdk_messages, **kwargs):
            nonlocal failure
            if failure is not None:
                raise failure
            try:
                check_active()
                if observations:
                    messages.append({'role': 'user', 'content': 'Tool observations: ' + json.dumps(observations, ensure_ascii=False)})
                    observations.clear()
                if len(json_utf8(messages)) > config['context_bytes']:
                    raise RunError('context_limit')
                step = len(usage)
                emit('model.started', step=step)
                response = generate(messages)
                check_active()
                action = model_response(response['action'], response['usage'])['action']
                usage.append(response['usage'])
                emit('model.completed', step=step, action=action, usage=response['usage'])
                if 'answer' in action:
                    calls = [('final', 'final_answer', {'answer': action['answer']})]
                else:
                    calls = []
                    for call in action['calls']:
                        if call['id'] in seen:
                            raise RunError('duplicate_tool_call_id')
                        seen.add(call['id'])
                        calls.append((call['id'], 'workspace', {'call_json': json.dumps(call)}))
                    messages.append({'role': 'assistant', 'content': json.dumps(action, ensure_ascii=False)})
                return ChatMessage.from_dict({'role': 'assistant', 'tool_calls': [
                    {'id': cid, 'type': 'function', 'function': {'name': name, 'arguments': args}}
                    for cid, name, args in calls
                ]})
            except Exception as exc:
                failure = exc
                raise

    agent = BoundedAgent(model=ProxyModel(model_id=config['model']), tools=[workspace],
                         max_steps=config['steps'], max_tool_threads=1, verbosity_level=-1)
    try:
        answer = agent.run(message)
    finally:
        if failure is not None:
            raise failure
    check_active()
    return str(answer), usage
