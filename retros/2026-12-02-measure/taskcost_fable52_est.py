# Estimate only: price claude-fable-5-2 like claude-fable-5-1 (assumption) and rerun taskcost.
import sys, runpy
sys.path.insert(0, '/Users/huntwu/.claude/skills/seven-phase/scripts')
import _usage
_usage.PRICES.setdefault('claude-fable-5-2', _usage.PRICES['claude-fable-5-1'])
sys.argv = ['taskcost.py'] + sys.argv[1:]
runpy.run_path('/Users/huntwu/.claude/skills/seven-phase/scripts/taskcost.py', run_name='__main__')
