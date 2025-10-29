#move to project root before using
from audio import record
for i in range(10):
    record(filename=f"samples/sample{i+1}.wav")