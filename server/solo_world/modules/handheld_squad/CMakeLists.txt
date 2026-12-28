# Include all squad translation units in xi_map, including their static registrars.
file(GLOB handheld_squad_sources CONFIGURE_DEPENDS "${CMAKE_CURRENT_LIST_DIR}/cpp/*.cpp")
target_sources(xi_map PRIVATE ${handheld_squad_sources})
target_link_libraries(xi_map PRIVATE nlohmann_json::nlohmann_json)
