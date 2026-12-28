-- The Python fixture seeds mature jobs and a failed delivery before the map boots.
local probe = Module:new('handheld_ventures_startup_test')

probe:addOverride('xi.server.onServerStart', function()
    super()
    local owner, blocked = 1001, 1002
    assert(type(xi.commands.venture.onTrigger) == 'function')
    local catalogue = HandheldVentureTasks()
    assert(#catalogue == 3 and catalogue[1].seconds == 3600)
    assert(HandheldSquadCreate(owner, 6, 'Leaving', xi.job.WHM, 1))
    assert(not HandheldVentureStart(blocked, 6, 'forage'), 'venture on foreign slot')
    assert(not HandheldVentureStart(owner, 6, 'madeup'), 'unknown task accepted')
    assert(HandheldVentureStart(owner, 6, 'forage'))
    assert(not HandheldVentureStart(owner, 6, 'survey'), 'duplicate dispatch')
    local v = HandheldVentures(owner)[6]
    assert(v.task == 'forage' and v.job == xi.job.WHM and v.seconds > 3500 and v.seconds <= 3600)
    assert(HandheldVentureClaim(owner, 6) == 'away')
    assert(not HandheldSquadRelease(owner, 6, 'Leaving'))
    assert(not HandheldSquadSetGear(owner, 6, xi.job.WHM, {}))
    assert(not HandheldSquadSetProfile(owner, 6, xi.job.WAR, 0, 'tank'))
    assert(HandheldVentureClaim(owner, 3) == 'claimed', 'mature claim failed')
    assert(HandheldVentureClaim(owner, 3) == 'missing', 'duplicate claim paid')
    assert(HandheldSquadRoster(owner)[3].jobs[xi.job.WAR].level == 75, 'venture exceeded level cap')
    -- A mate never outgrows the owner's own limit break, and its parcels still arrive.
    for _, unbroken in ipairs({ 1004, 1005 }) do
        assert(HandheldVentureClaim(unbroken, 1) == 'capped', 'limit break ceiling was not reported')
        local trained = HandheldSquadRoster(unbroken)[1].jobs[xi.job.WHM]
        assert(trained.level == 50, 'venture trained past the limit break: ' .. trained.level)
        assert(HandheldVentureClaim(unbroken, 1) == 'missing', 'capped claim was paid twice')
    end
    assert(HandheldVentureClaim(blocked, 3) == 'retry', 'mail failure was not reported')
    assert(HandheldVentures(blocked)[3].task == 'caravan', 'failed mail consumed assignment')
    assert(HandheldVentureClaim(owner, 4) == 'mailbox', 'parcel limit ignored')
    assert(HandheldVentureClaim(1003, 3) == 'mailbox', 'ordinary deliveries ignored the world mailbox limit')
    print('Handheld native ventures passed')
end)
