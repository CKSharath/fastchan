# fastchan - common tasks. Requires Python >= 3.11 and FFmpeg/ffprobe on PATH.
VENV ?= .venv
PY   := $(VENV)/bin/python

.PHONY: install test selftest demo clean

$(VENV):
	python3 -m venv $(VENV)

install: $(VENV)      ## create .venv and install fastchan (editable) + pytest
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -e ".[test]"
	@echo "activate with: source $(VENV)/bin/activate"

test: install         ## unit tests + 60 s end-to-end channel test
	$(PY) -m pytest -q tests

selftest: install     ## CLI walkthrough: demo channel, monitor 3 outputs, record -> PASS
	PATH="$(abspath $(VENV))/bin:$$PATH" bash scripts/selftest.sh

demo: install         ## create ./demo-channel, prepare it and serve on :8090
	$(VENV)/bin/fastchan init demo-channel --demo
	cd demo-channel && ../$(VENV)/bin/fastchan prepare && ../$(VENV)/bin/fastchan serve

clean:
	rm -rf $(VENV) *.egg-info .pytest_cache demo-channel
