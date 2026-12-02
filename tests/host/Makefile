CXX ?= g++
OUT ?= ../../build/host
.PHONY: test
test:
	mkdir -p "$(OUT)"
	$(CXX) -std=c++17 -Wall -Wextra -Werror $(CPPFLAGS) $(CXXFLAGS) contracts.cpp -o "$(OUT)/contracts"
	"$(OUT)/contracts"
	@echo "Outbox and scan station contracts passed"
